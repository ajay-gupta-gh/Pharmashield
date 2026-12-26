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


@pytest.fixture
def snapshot_settings(tmp_path):
    """Small test fixture using column names observed in the user's live tables."""
    rows = {
        "bronze.sales": [{"medicine_id": "MED_001", "region": "Mumbai", "sales_date": "2025-12-31", "quantity": 10}],
        "silver.sales": [{"medicine_id": "MED_001", "region": "Mumbai", "sales_date": "2025-12-31", "quantity": 10}],
        "silver.inventory": [{"medicine_id": "MED_001", "region": "Mumbai", "warehouse_id": "WH1", "stock_quantity": 100}],
        "silver.suppliers": [
            {"supplier_id": "SUP1", "medicine_id": "MED_001", "lead_time_days": 5, "on_time_delivery_rate": 0.95, "qualified": True},
            {"supplier_id": "SUP1", "medicine_id": "MED_002", "lead_time_days": 6, "on_time_delivery_rate": 0.96, "qualified": True},
        ],
        "gold.inventory_summary": [{"medicine_id": "MED_001", "region": "Mumbai", "available_stock": 100}],
        "gold.forecasting_features": [{"medicine_id": "MED_001", "region": "Mumbai", "quantity": 10, "lag_1": 9}],
        "gold.model_predictions": [
            {"medicine_id": "MED_001", "region": "Mumbai", "sales_date": "2025-12-31", "quantity": 10, "predicted_demand": 12},
            {"medicine_id": "MED_002", "region": "Mumbai", "sales_date": "2025-12-31", "quantity": 20, "predicted_demand": 18},
        ],
        "gold.demand_forecasts": [{"medicine_id": "MED_001", "region": "Mumbai", "forecast_date": "2026-01-01", "predicted_demand": 12}],
        "gold.shortage_risk": [
            {"medicine_id": "MED_003", "region": "Mumbai", "forecast_date": "2026-01-05", "shortage_quantity": 0, "risk_level": "Low"},
            {"medicine_id": "MED_006", "region": "Hyderabad", "forecast_date": "2026-01-05", "shortage_quantity": 479, "risk_level": "High"},
            {"medicine_id": "MED_002", "region": "Hyderabad", "forecast_date": "2026-01-05", "shortage_quantity": 397, "risk_level": "High"},
            {"medicine_id": "MED_002", "region": "Bengaluru", "forecast_date": "2026-01-06", "shortage_quantity": 280, "risk_level": "High"},
            {"medicine_id": "MED_001", "region": "Mumbai", "forecast_date": "2026-01-07", "shortage_quantity": 134, "risk_level": "High"},
        ],
        "gold.inventory_transfers": [{"medicine_id": "MED_001", "source_region": "Mumbai", "destination_region": "Hyderabad", "transfer_quantity": 20, "status": "Pending"}],
        "gold.expiry_risk": [{"medicine_id": "MED_001", "region": "Mumbai", "batch_id": "B1", "expiry_date": "2026-01-20", "units_at_risk": 10}],
        "gold.model_monitoring": [
            {"sales_date": "2025-12-30", "WAPE": 8.78, "status": "CONTINUE_MONITORING", "scenario": "Normal"},
            {"sales_date": "2025-12-31", "WAPE": 38, "status": "RETRAINING_REQUESTED", "scenario": "Surge"},
        ],
        "gold.rollback_events": [{"event_time": "2025-12-31T12:00:00Z", "failed_version": 2, "rollback_target": 1, "reason": "SIMULATED_DEPLOYMENT_FAILURE", "status": "SUCCESS"}],
    }
    tables = {}
    for schema, name in EXPECTED_TABLES:
        key = f"{schema}.{name}"
        records = rows.get(key, [])
        columns = list(records[0]) if records else ["medicine_id", "region", "sales_date", "quantity"]
        tables[f"pharmashield.{key}"] = {"columns": columns, "row_count": len(records), "rows": records}
    destination = tmp_path / "snapshot.json"
    destination.write_text(json.dumps({
        "format_version": 1, "source": "databricks", "catalog": "pharmashield",
        "exported_at": "2026-12-26T06:00:00+00:00", "reference_date": "2025-12-31", "tables": tables,
    }))
    return Settings(data_mode_setting="snapshot", snapshot_path=str(destination), log_level="WARNING")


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
