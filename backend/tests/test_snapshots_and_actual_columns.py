from __future__ import annotations

import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.cache import TTLCache
from app.config import Settings
from app.db import EXPECTED_TABLES, DatabricksClient
from app.main import create_app
from app.services.data_service import PharmaShieldDataService
from app.snapshot import SnapshotClient



def test_snapshot_all_endpoints_use_local_tables(snapshot_settings, monkeypatch):
    def reject_cloud(*args, **kwargs):
        pytest.fail("Snapshot mode attempted a Databricks connection")
    monkeypatch.setattr(DatabricksClient, "_connection", reject_cloud)
    client = TestClient(create_app(settings=snapshot_settings))
    paths = ["health", "filters", "overview", "forecasts", "shortages", "inventory", "transfers", "expiry", "suppliers", "monitoring", "model-performance", "data-quality", "rollback", "architecture"]
    for path in paths:
        response = client.get(f"/api/{path}")
        assert response.status_code == 200, response.text
        assert response.headers["X-PharmaShield-Mode"] == "snapshot"
        data = response.json()
        if path != "health":
            assert data["provenance"]["is_live"] is False
            assert data["provenance"]["exported_at"] == "2026-12-26T06:00:00+00:00"
            assert data["provenance"]["missing_tables"] == []
    health = client.get("/api/health").json()
    assert health["snapshot_loaded"] is True
    assert health["databricks_connected"] is False
    assert health["select_1_ok"] is None


def test_actual_column_mapping_and_unique_suppliers(snapshot_settings):
    service = PharmaShieldDataService(snapshot_settings)
    performance = service.get_model_performance()
    assert performance.metrics == {"mae": 2.0, "rmse": 2.0, "wape": 13.33}
    assert len(performance.actual_vs_predicted) == 1
    suppliers = service.get_suppliers()
    assert suppliers.summary["total_suppliers"] == 1
    assert suppliers.summary["qualified_count"] == 1
    assert suppliers.summary["high_risk_suppliers"] == 0
    assert service.get_shortages().summary["total_peak_shortage_units"] == 1290
    assert service.get_shortages().summary["unique_sku_region_alerts"] == 4
    assert service.get_inventory().summary["total_available_stock"] == 100
    assert service.get_filters().warehouses == ["WH1"]
    monitoring = service.get_monitoring()
    assert monitoring.summary["retraining_triggers_observed"] == 1
    assert monitoring.summary["active_version"] == "Unverified"
    rollback = service.get_rollback().events[0]
    assert rollback["timestamp"] == "2025-12-31T12:00:00Z"
    assert rollback["to_version"] == "1"
    assert rollback["verified"] is False


def test_snapshot_missing_and_invalid_files_remain_snapshot(snapshot_settings):
    snapshot_settings.snapshot_file.write_text('{"invalid": true}')
    service = PharmaShieldDataService(snapshot_settings)
    assert service.get_health().status == "degraded"
    assert service.get_health().snapshot_loaded is False
    assert service.get_inventory().summary["total_available_stock"] is None
    assert service.get_inventory().provenance.mode == "snapshot"
    snapshot_settings.snapshot_file.unlink()
    assert SnapshotClient(snapshot_settings).error is not None


def test_expiry_uses_export_reference_date_and_inventory_batch(snapshot_settings):
    response = PharmaShieldDataService(snapshot_settings).get_expiry()
    assert response.provenance.reference_date == "2025-12-31"
    assert response.records[0]["days_to_expiry"] == 20
    assert response.records[0]["warehouse_id"] == "WH1"
    assert response.records[0]["risk_level"] == "Critical"
    assert response.summary["critical_batches_30d"] == 1
    assert response.buckets[0]["units_at_risk"] == 10


def test_supplier_scorecard_has_one_row_per_supplier(snapshot_settings):
    response = PharmaShieldDataService(snapshot_settings).get_suppliers()
    assert len(response.records) == response.summary["total_suppliers"] == 1
    assert response.records[0]["source_records"] == 2
    assert response.records[0]["lead_time_days"] == 5.5
    assert response.records[0]["on_time_rate_pct"] == 95.5
    assert response.records[0]["qualification_status"] == "Qualified"


def test_missing_inventory_threshold_is_unavailable(snapshot_settings):
    response = PharmaShieldDataService(snapshot_settings).get_inventory()
    assert response.summary["low_cover_positions"] is None
    assert response.summary["inventory_positions"] == 1


def test_prototype_plan_keeps_allocation_stable_when_filtering_warehouse(snapshot_settings):
    bundle = json.loads(snapshot_settings.snapshot_file.read_text())
    inventory = bundle["tables"]["pharmashield.silver.inventory"]
    inventory["rows"].append({**inventory["rows"][0], "warehouse_id": "WH2", "batch_id": "B2", "stock_quantity": 0})
    inventory["row_count"] = 2
    forecasts = bundle["tables"]["pharmashield.gold.demand_forecasts"]
    forecasts["rows"] = [{**forecasts["rows"][0], "forecast_date": f"2026-01-{day:02d}"} for day in range(1, 8)]
    forecasts["row_count"] = 7
    snapshot_settings.snapshot_file.write_text(json.dumps(bundle))
    service = PharmaShieldDataService(snapshot_settings)
    all_positions = service.get_inventory()
    filtered = service.get_inventory(warehouse_id="WH1")
    assert all_positions.planning["positions_estimated"] == 2
    assert all_positions.planning["reorder_candidates"] == 1
    assert filtered.planning["positions_estimated"] == 1
    assert filtered.planning["positions"][0] == all_positions.planning["positions"][0]
    assert filtered.planning["positions"][0]["estimated_daily_demand"] == 6
    assert filtered.records[0]["safety_stock"] is None
    assert filtered.records[0]["reserved_stock"] is None


def test_forecast_estimates_preserve_missing_source_bounds(snapshot_settings):
    from datetime import date, timedelta
    bundle = json.loads(snapshot_settings.snapshot_file.read_text())
    predictions = bundle["tables"]["pharmashield.gold.model_predictions"]
    predictions["rows"] = [{**predictions["rows"][0], "sales_date": (date(2025, 10, 1) + timedelta(days=day)).isoformat()} for day in range(40)]
    predictions["row_count"] = 40
    snapshot_settings.snapshot_file.write_text(json.dumps(bundle))
    response = PharmaShieldDataService(snapshot_settings).get_forecasts()
    assert response.uncertainty["status"] == "available"
    assert response.uncertainty["historical_coverage_pct"] == 100
    assert response.forecasts[0]["estimated_lower_bound"] == 10
    assert response.forecasts[0]["estimated_upper_bound"] == 14
    assert response.forecasts[0]["lower_bound"] is None
    assert response.forecasts[0]["upper_bound"] is None


def test_partial_forecast_intervals_are_not_aggregated_as_complete(snapshot_settings):
    bundle = json.loads(snapshot_settings.snapshot_file.read_text())
    table = bundle["tables"]["pharmashield.gold.demand_forecasts"]
    table["columns"].extend(["lower_bound", "upper_bound"])
    table["rows"][0].update(lower_bound=10, upper_bound=14)
    table["rows"].append({**table["rows"][0], "medicine_id": "MED_002", "lower_bound": None, "upper_bound": None})
    table["row_count"] = 2
    snapshot_settings.snapshot_file.write_text(json.dumps(bundle))
    response = PharmaShieldDataService(snapshot_settings).get_forecasts()
    assert response.forecasts[0]["predicted_demand"] == 24
    assert response.forecasts[0]["lower_bound"] is None
    assert response.forecasts[0]["upper_bound"] is None
    assert "forecast_intervals" in response.provenance.unavailable_fields


def test_health_status_is_not_retraining_execution_evidence(snapshot_settings):
    bundle = json.loads(snapshot_settings.snapshot_file.read_text())
    rows = bundle["tables"]["pharmashield.gold.model_monitoring"]["rows"]
    rows[0]["status"] = "HEALTHY"
    rows[1]["status"] = "DEGRADED"
    snapshot_settings.snapshot_file.write_text(json.dumps(bundle))
    response = PharmaShieldDataService(snapshot_settings).get_monitoring()
    assert response.summary["retraining_triggers_observed"] is None
    assert response.retraining_decisions == []
    assert response.summary["health_status"] == "Degraded"
    assert response.warnings


def test_workflow_task_results_do_not_claim_model_promotion(snapshot_settings):
    bundle = json.loads(snapshot_settings.snapshot_file.read_text())
    for row in bundle["tables"]["pharmashield.gold.model_monitoring"]["rows"]:
        row["status"] = "DEGRADED"
    evidence = {
        "job_name": "PharmaShield_AI_Demo_Workflow",
        "captured_at": "2026-12-26T12:00:00+00:00",
        "runs": [{"run_id": 1, "tasks": [{"task_key": "retrain_model", "state": {"result_state": "SUCCESS"}}]}],
    }
    bundle["workflow_evidence"] = evidence
    snapshot_settings.snapshot_file.write_text(json.dumps(bundle))
    service = PharmaShieldDataService(snapshot_settings)
    response = service.get_monitoring()
    assert response.workflow_evidence == evidence
    assert response.summary["active_version"] == "Unverified"
    assert response.summary["retraining_triggers_observed"] is None
    assert response.warnings == []
    assert service.get_rollback().events[0]["verified"] is False


def test_historical_rollback_proof_remains_distinct_from_later_alias_state(snapshot_settings):
    bundle = json.loads(snapshot_settings.snapshot_file.read_text())
    table = bundle["tables"]["pharmashield.gold.rollback_events"]
    table["columns"].append("model_alias")
    table["rows"][0]["model_alias"] = "DemoChampion"
    event = table["rows"][0]
    bundle["rollback_evidence"] = [{
        "source": "databricks_workspace_saved_notebook_outputs", "event_time": event["event_time"],
        "from_version": "2", "to_version": "1", "model_alias": "DemoChampion", "reason": event["reason"],
        "historical_execution_verified": True, "restored_version_readback": "1",
    }]
    bundle["registry_evidence"] = {"captured_at": "2026-12-27T00:00:00Z", "aliases": [{"alias_name": "demochampion", "version_num": 3}]}
    snapshot_settings.snapshot_file.write_text(json.dumps(bundle))
    response = PharmaShieldDataService(snapshot_settings).get_rollback()
    assert response.events[0]["verified"] is True
    assert response.events[0]["current_alias_version"] == "3"
    assert response.events[0]["to_version"] == "1"
    assert response.summary["verified_events"] == 1
    table["rows"][0]["status"] = "FAILED"
    snapshot_settings.snapshot_file.write_text(json.dumps(bundle))
    assert PharmaShieldDataService(snapshot_settings).get_rollback().events[0]["verified"] is False


def test_snapshot_row_counts_and_filters(snapshot_settings):
    db = SnapshotClient(snapshot_settings)
    assert db.fetch_table_count("quarantine", "sales") == (0, None)
    assert db.fetch_table_count("missing", "table")[0] is None
    rows, _, error = db.fetch_table_rows("gold", "model_predictions", {"medicine": ("medicine_id", "MED_002")})
    assert error is None
    assert len(rows) == 1 and rows[0]["medicine_id"] == "MED_002"
    bundle = json.loads(snapshot_settings.snapshot_file.read_text())
    bundle["tables"]["pharmashield.gold.model_predictions"]["row_count"] = 100
    snapshot_settings.snapshot_file.write_text(json.dumps(bundle))
    assert SnapshotClient(snapshot_settings).error is not None


def test_auto_mode_prefers_snapshot_even_with_credentials(snapshot_settings):
    settings = replace(snapshot_settings, data_mode_setting="auto")
    assert settings.effective_mode == "snapshot"
    settings.snapshot_file.unlink()
    assert settings.effective_mode == "demo"


def test_auto_mode_is_stable_until_service_restart(snapshot_settings):
    settings = replace(snapshot_settings, data_mode_setting="auto")
    service = PharmaShieldDataService(settings)
    settings.snapshot_file.unlink()
    assert service.mode == "snapshot"
    assert service.get_health().snapshot_loaded is True
    assert PharmaShieldDataService(settings).mode == "demo"


def test_stopped_warehouse_never_opens_sql_connection(monkeypatch):
    from io import BytesIO
    from databricks import sql
    monkeypatch.setattr("app.db.urlopen", lambda *a, **k: BytesIO(b'{"state":"STOPPED"}'))
    monkeypatch.setattr(sql, "connect", lambda **kwargs: pytest.fail("Started SQL on stopped warehouse"))
    settings = Settings(
        data_mode_setting="live", databricks_server_hostname="test.azuredatabricks.net",
        databricks_http_path="/sql/1.0/warehouses/abc123", databricks_token="test-token",
    )
    ok, error = DatabricksClient(settings, TTLCache(0)).test_select_1()
    assert ok is False
    assert "Start it manually" in error


def test_export_snapshot_atomic_write_and_failure_preserves_file(snapshot_settings, monkeypatch):
    import importlib.util
    from pathlib import Path
    module_path = Path(__file__).resolve().parents[2] / "scripts" / "export_snapshot.py"
    spec = importlib.util.spec_from_file_location("export_snapshot", module_path)
    exporter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(exporter)
    bundle = json.loads(snapshot_settings.snapshot_file.read_text())

    class ExportFixture:
        def __init__(self, *args):
            pass

        def display_table_name(self, schema, table):
            return f"pharmashield.{schema}.{table}"

        def full_table_name(self, schema, table):
            return self.display_table_name(schema, table)

        def inspect_table_columns(self, schema, table):
            return bundle["tables"][self.display_table_name(schema, table)]["columns"]

        def execute_read_only(self, query, use_cache=False):
            return bundle["tables"][query.removeprefix("SELECT * FROM ")]["rows"]

    monkeypatch.setattr(exporter, "get_settings", lambda: snapshot_settings)
    monkeypatch.setattr(exporter, "DatabricksClient", ExportFixture)
    monkeypatch.setattr("sys.argv", ["export_snapshot.py", "--allow-cloud"])
    assert exporter.main() == 0
    assert SnapshotClient(snapshot_settings).error is None
    previous = snapshot_settings.snapshot_file.read_bytes()

    def fail_query(*args, **kwargs):
        raise RuntimeError("Simulated query failure")

    monkeypatch.setattr(ExportFixture, "execute_read_only", fail_query)
    with pytest.raises(RuntimeError):
        exporter.main()
    assert snapshot_settings.snapshot_file.read_bytes() == previous


def test_export_requires_explicit_cloud_approval(monkeypatch):
    import runpy
    from pathlib import Path
    monkeypatch.setattr("sys.argv", ["export_snapshot.py"])
    module = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts" / "export_snapshot.py"))
    with pytest.raises(SystemExit) as exc:
        module["main"]()
    assert exc.value.code == 2
