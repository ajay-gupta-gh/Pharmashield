from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import ReadOnlyViolationError, assert_read_only_sql, validate_table_ref
from app.main import create_app
from app.services.data_service import PharmaShieldDataService


def test_read_only_sql_guardrail_blocks_mutations():
    assert_read_only_sql("SELECT 1")
    assert_read_only_sql("DESCRIBE TABLE `pharmashield`.`gold`.`demand_forecasts`")
    assert_read_only_sql("WITH cte AS (SELECT 1 AS a) SELECT * FROM cte")

    for bad_sql in [
        "DROP TABLE pharmashield.gold.demand_forecasts",
        "DELETE FROM pharmashield.silver.sales WHERE 1=1",
        "INSERT INTO pharmashield.bronze.sales VALUES (1)",
        "UPDATE pharmashield.silver.inventory SET stock = 0",
        "SELECT 1; DROP TABLE foo",
    ]:
        with pytest.raises(ReadOnlyViolationError):
            assert_read_only_sql(bad_sql)


def test_validate_table_ref_rejects_injection():
    assert validate_table_ref("pharmashield", "gold", "demand_forecasts") == "`pharmashield`.`gold`.`demand_forecasts`"
    with pytest.raises(ValueError):
        validate_table_ref("pharmashield", "gold; DROP TABLE x", "demand_forecasts")


def test_validation_rejects_bad_filters_and_dates(demo_client: TestClient):
    r1 = demo_client.get("/api/forecasts?medicine=MED-001;DROP")
    assert r1.status_code == 422

    r2 = demo_client.get("/api/shortages?date_from=not-a-date")
    assert r2.status_code == 422

    r3 = demo_client.get("/api/forecasts?date_from=2025-12-31&date_to=2025-12-01")
    assert r3.status_code == 422


@pytest.mark.parametrize("invalid_date", ["2025-02-30", "2025-13-01", "2025-00-01", "0000-01-01"])
def test_validation_rejects_impossible_calendar_dates(demo_client: TestClient, invalid_date: str):
    response = demo_client.get("/api/forecasts", params={"date_from": invalid_date})
    assert response.status_code == 422
    assert "valid calendar date" in response.json()["detail"]


def test_live_mode_missing_tables_return_unavailable_not_zero():
    """Verify live mode distinguishes unavailable data (None) from genuine zero (0)."""
    settings = Settings(
        databricks_server_hostname="adb-example.azuredatabricks.net",
        databricks_http_path="/sql/1.0/warehouses/fake",
        databricks_token="fake-token-not-real-123456",
        data_mode_setting="live",
        cache_ttl_seconds=0,
    )
    service = PharmaShieldDataService(settings=settings)
    # Stub DB calls to simulate inaccessible tables / warehouse offline
    service.db.inspect_table_columns = lambda s, t: None  # type: ignore
    service.db.fetch_table_rows = lambda s, t, filters=None, limit=5000: ([], [], f"Table {s}.{t} unavailable")  # type: ignore
    service.db.test_select_1 = lambda: (False, "Connection refused")  # type: ignore

    client = TestClient(create_app(settings=settings, data_service=service))

    health = client.get("/api/health").json()
    assert health["mode"] == "live"
    assert health["databricks_connected"] is False
    assert health["status"] == "degraded"

    shortages = client.get("/api/shortages").json()
    assert shortages["provenance"]["is_live"] is True
    assert shortages["summary"]["unique_sku_region_alerts"] is None
    assert shortages["summary"]["total_peak_shortage_units"] is None
    assert len(shortages["provenance"]["missing_tables"]) == 1

    inv = client.get("/api/inventory").json()
    assert inv["summary"]["total_available_stock"] is None

    mon = client.get("/api/monitoring").json()
    assert mon["summary"]["health_status"] == "Unavailable"
    assert mon["summary"]["latest_wape_pct"] is None

    rb = client.get("/api/rollback").json()
    assert rb["summary"]["total_rollback_events"] is None


def test_live_mode_unverified_rollback_not_marked_verified():
    settings = Settings(
        databricks_server_hostname="adb-example.azuredatabricks.net",
        databricks_http_path="/sql/1.0/warehouses/fake",
        databricks_token="fake-token-not-real-123456",
        data_mode_setting="live",
        cache_ttl_seconds=0,
    )
    service = PharmaShieldDataService(settings=settings)
    service.db.fetch_table_rows = lambda s, t, filters=None, limit=5000: (  # type: ignore
        [{"event_id": "R1", "from_version": "v2", "to_version": "v1", "status": "pending_check"}],
        ["event_id", "from_version", "to_version", "status"],
        None,
    )
    resp = service.get_rollback()
    assert resp.summary["verified_events"] == 0
    assert resp.summary["unverified_events"] == 1
    assert resp.events[0]["verified"] is False
    assert "Unverified" in resp.events[0]["verification_status"]
