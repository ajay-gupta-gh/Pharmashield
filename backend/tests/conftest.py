from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import EXPECTED_TABLES
from app.main import create_app


@pytest.fixture
def demo_settings() -> Settings:
    return Settings(
        databricks_server_hostname="",
        databricks_http_path="",
        databricks_token="",
        databricks_catalog="pharmashield",
        data_mode_setting="demo",
        cache_ttl_seconds=60,
        log_level="WARNING",
    )


@pytest.fixture
def demo_client(demo_settings: Settings) -> TestClient:
    app = create_app(settings=demo_settings)
    return TestClient(app)


@pytest.fixture
def snapshot_settings(tmp_path):
    """Small test fixture using column names observed in the user's live tables."""
    rows = {
        "bronze.sales": [{"medicine_id": "MED_001", "region": "Mumbai", "sales_date": "2025-12-31", "quantity": 10}],
        "silver.sales": [{"medicine_id": "MED_001", "region": "Mumbai", "sales_date": "2025-12-31", "quantity": 10}],
        "silver.inventory": [{"medicine_id": "MED_001", "region": "Mumbai", "warehouse_id": "WH1", "batch_id": "B1", "stock_quantity": 100, "snapshot_date": "2025-12-31"}],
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
