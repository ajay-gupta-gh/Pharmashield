from __future__ import annotations

from typing import Any, Dict, Iterable, Optional, Sequence

# Logical field -> ordered candidate column names commonly seen in Delta medallion tables
COLUMN_ALIASES: Dict[str, Sequence[str]] = {
    "medicine_id": ("medicine_id", "sku_id", "sku", "drug_id", "product_id", "med_id", "item_id"),
    "region": ("region", "region_name", "location", "city", "zone"),
    "warehouse_id": ("warehouse_id", "warehouse", "wh_id", "depot_id", "facility_id"),
    "supplier_id": ("supplier_id", "vendor_id", "supplier_code", "supplier"),
    "supplier_name": ("supplier_name", "vendor_name", "name"),
    "date": ("date", "sale_date", "sales_date", "event_time", "event_date", "forecast_date", "snapshot_date", "ds", "prediction_date", "timestamp", "checked_at", "run_date"),
    "forecast_date": ("forecast_date", "target_date", "prediction_date", "date", "ds"),
    "demand": ("units_sold", "demand", "sales_qty", "quantity_sold", "quantity", "actual_demand", "actual", "qty", "y"),
    "predicted_demand": ("predicted_demand", "forecast_demand", "forecast_qty", "forecast", "prediction", "predicted", "yhat", "y_pred", "predicted_sales"),
    "actual_demand": ("actual_demand", "actual", "units_sold", "y_true", "y", "demand", "sales_qty", "quantity"),
    "lower_bound": ("lower_bound", "forecast_lower", "ci_lower", "yhat_lower", "p10"),
    "upper_bound": ("upper_bound", "forecast_upper", "ci_upper", "yhat_upper", "p90"),
    "available_stock": ("available_stock", "stock_quantity", "available_qty", "stock_on_hand", "on_hand_qty", "current_stock", "quantity_on_hand", "inventory_qty", "stock_qty", "total_stock", "stock"),
    "reserved_stock": ("reserved_stock", "reserved_qty", "allocated_qty", "committed_stock"),
    "safety_stock": ("safety_stock", "reorder_point", "min_stock", "threshold_stock"),
    "shortage_date": ("shortage_date", "expected_shortage_date", "stockout_date", "date", "forecast_date"),
    "shortage_qty": ("shortage_qty", "shortage_quantity", "projected_shortage", "deficit_qty", "stockout_qty", "shortfall_qty", "cumulative_shortage"),
    "is_cumulative_shortage": ("is_cumulative", "cumulative_flag"),
    "risk_level": ("risk_level", "severity", "risk_severity", "risk_category", "alert_level", "status"),
    "risk_score": ("risk_score", "shortage_probability", "probability", "score"),
    "source_region": ("source_region", "from_region", "origin_region", "source_warehouse", "from_warehouse"),
    "destination_region": ("destination_region", "dest_region", "to_region", "target_region", "destination_warehouse", "to_warehouse"),
    "source_warehouse": ("source_warehouse", "from_warehouse", "origin_warehouse"),
    "destination_warehouse": ("destination_warehouse", "dest_warehouse", "to_warehouse", "target_warehouse"),
    "transfer_qty": ("transfer_qty", "recommended_qty", "recommended_transfer_qty", "transfer_quantity", "quantity", "qty"),
    "approval_status": ("approval_status", "status", "transfer_status", "state"),
    "batch_id": ("batch_id", "lot_id", "batch_number", "lot_number"),
    "expiry_date": ("expiry_date", "expiration_date", "exp_date", "best_before"),
    "days_to_expiry": ("days_to_expiry", "days_until_expiry", "remaining_days", "shelf_life_days"),
    "units_at_risk": ("units_at_risk", "expiring_qty", "quantity_at_risk", "qty_at_risk", "quantity", "batch_qty", "stock_qty"),
    "expiry_risk_level": ("expiry_risk_level", "risk_level", "severity", "risk_category", "status"),
    "lead_time_days": ("lead_time_days", "lead_time", "avg_lead_time_days", "delivery_lead_time"),
    "on_time_rate": ("on_time_delivery_rate", "on_time_rate", "otd_rate", "otd_pct", "reliability_score"),
    "qualification_status": ("qualification_status", "qualified", "qualified_status", "supplier_status", "status", "tier", "approved"),
    "quarantine_reason": ("quarantine_reason", "rejection_reason", "error_reason", "validation_error", "reason", "dq_issue", "issue"),
    "mae": ("mae", "mean_absolute_error"),
    "rmse": ("rmse", "root_mean_squared_error"),
    "wape": ("wape", "weighted_absolute_percentage_error", "wmape"),
    "mape": ("mape", "mean_absolute_percentage_error"),
    "drift_score": ("drift_score", "degradation_pct", "psi", "error_increase_pct"),
    "model_version": ("model_version", "version", "active_version", "candidate_version"),
    "retrain_decision": ("retrain_decision", "retraining_decision", "action", "decision", "trigger_retraining"),
    "scenario": ("scenario", "demand_scenario", "regime", "mode", "traffic_type", "is_surge"),
    "rollback_from": ("from_version", "previous_version", "rolled_back_from", "failed_version", "source_version"),
    "rollback_to": ("to_version", "rollback_target", "restored_version", "rolled_back_to", "target_version", "stable_version"),
    "rollback_status": ("verification_status", "status", "execution_status", "verified", "result"),
    "rollback_reason": ("reason", "rollback_reason", "trigger_reason", "cause"),
}


def find_column(columns: Iterable[str], logical_name: str) -> Optional[str]:
    """Return actual column name matching a logical field (case-insensitive), or None."""
    lookup = {col.lower(): col for col in columns}
    for alias in COLUMN_ALIASES.get(logical_name, (logical_name,)):
        if alias.lower() in lookup:
            return lookup[alias.lower()]
    return None


def resolve_schema(columns: Iterable[str], logical_names: Iterable[str]) -> Dict[str, Optional[str]]:
    col_list = list(columns)
    return {name: find_column(col_list, name) for name in logical_names}


def pick(row: Dict[str, Any], mapping: Dict[str, Optional[str]], key: str, default: Any = None) -> Any:
    col = mapping.get(key)
    if col is None:
        return default
    return row.get(col, default)
