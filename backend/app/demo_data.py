"""
Deterministic offline synthetic demo dataset for PharmaShield AI.

IMPORTANT:
- Used ONLY when Azure Databricks credentials are missing or PHARMASHIELD_DATA_MODE=demo.
- Every response served from this module is explicitly labelled mode="demo",
  is_live=False, is_synthetic_data=True.
- Matches the documented prototype scale:
    * 20 synthetic medicine SKUs (MED-001 .. MED-020) — no invented drug names
    * 3 regions: Bengaluru, Mumbai, Hyderabad
    * 6 warehouses (2 per region)
    * 5 suppliers (SUP-001 .. SUP-005) — no invented regulatory claims
    * 365 days of historical data ending on SIMULATION_REFERENCE_DATE (2025-12-31)
    * 7-day demand forecast horizon (2026-01-01 .. 2026-01-07)
"""
from __future__ import annotations

import math
import random
from datetime import date, timedelta
from typing import Any, Dict, List

SIMULATION_REFERENCE_DATE = date(2025, 12, 31)
HISTORY_DAYS = 365
FORECAST_DAYS = 7

REGIONS = ["Bengaluru", "Mumbai", "Hyderabad"]
WAREHOUSES_BY_REGION = {
    "Bengaluru": ["WH-BLR-01", "WH-BLR-02"],
    "Mumbai": ["WH-MUM-01", "WH-MUM-02"],
    "Hyderabad": ["WH-HYD-01", "WH-HYD-02"],
}
WAREHOUSES = [w for r in REGIONS for w in WAREHOUSES_BY_REGION[r]]
MEDICINES = [f"MED-{i:03d}" for i in range(1, 21)]
SUPPLIERS = [f"SUP-{i:03d}" for i in range(1, 6)]

# Surge SKUs deliberately included so demo showcases demand surge detection & retraining
_SURGE_TARGETS = {
    ("MED-003", "Bengaluru"): 1.48,
    ("MED-007", "Mumbai"): 1.42,
    ("MED-012", "Hyderabad"): 1.38,
    ("MED-015", "Bengaluru"): 1.32,
}


def build_demo_dataset() -> Dict[str, Any]:
    rng = random.Random(42025)

    # 1. Suppliers (5 synthetic vendors — strictly operational prototype fields)
    supplier_specs = [
        ("SUP-001", "Synthetic Supplier 01", "Bengaluru", 7, 96.4, "Qualified"),
        ("SUP-002", "Synthetic Supplier 02", "Mumbai", 9, 93.1, "Qualified"),
        ("SUP-003", "Synthetic Supplier 03", "Hyderabad", 12, 88.5, "Conditional"),
        ("SUP-004", "Synthetic Supplier 04", "Mumbai", 16, 81.2, "Under Review"),
        ("SUP-005", "Synthetic Supplier 05", "Bengaluru", 11, 90.4, "Qualified"),
    ]
    suppliers: List[Dict[str, Any]] = []
    for sup_id, label, base_region, lead_time, otd, qual in supplier_specs:
        suppliers.append(
            {
                "supplier_id": sup_id,
                "supplier_label": label,
                "base_region": base_region,
                "lead_time_days": lead_time,
                "on_time_rate_pct": otd,
                "qualification_status": qual,
                "sku_count": 4,
            }
        )

    # Base daily demand per SKU and region
    base_demand: Dict[tuple, float] = {}
    for idx, med in enumerate(MEDICINES):
        sku_scale = 32 + (idx * 7) % 68
        for r_idx, region in enumerate(REGIONS):
            reg_factor = [1.12, 1.05, 0.92][r_idx]
            base_demand[(med, region)] = round(sku_scale * reg_factor, 1)

    # 2. Historical daily sales (365 days across 20 SKUs x 3 regions)
    start_date = SIMULATION_REFERENCE_DATE - timedelta(days=HISTORY_DAYS - 1)
    historical_sales: List[Dict[str, Any]] = []
    for d in range(HISTORY_DAYS):
        cur_date = start_date + timedelta(days=d)
        seasonal = 1.0 + 0.14 * math.sin((2.0 * math.pi * d) / 365.0)
        dow_factor = 0.86 if cur_date.weekday() >= 5 else 1.04
        date_str = cur_date.isoformat()
        for med in MEDICINES:
            for region in REGIONS:
                mu = base_demand[(med, region)] * seasonal * dow_factor
                noise = rng.uniform(-0.11, 0.11)
                qty = max(1, int(round(mu * (1.0 + noise))))
                historical_sales.append(
                    {
                        "date": date_str,
                        "medicine_id": med,
                        "region": region,
                        "units_sold": qty,
                    }
                )

    # 3. 7-day demand forecasts (relative to historical reference date 2025-12-31)
    forecasts: List[Dict[str, Any]] = []
    for med in MEDICINES:
        for region in REGIONS:
            mu = base_demand[(med, region)]
            surge_mult = _SURGE_TARGETS.get((med, region), 1.0)
            for h in range(1, FORECAST_DAYS + 1):
                f_date = SIMULATION_REFERENCE_DATE + timedelta(days=h)
                dow_factor = 0.88 if f_date.weekday() >= 5 else 1.05
                pred = max(2.0, round(mu * dow_factor * surge_mult * rng.uniform(0.96, 1.04), 1))
                spread = round(pred * (0.08 + 0.015 * h), 1)
                forecasts.append(
                    {
                        "forecast_date": f_date.isoformat(),
                        "horizon_day": h,
                        "medicine_id": med,
                        "region": region,
                        "predicted_demand": pred,
                        "lower_bound": max(0.0, round(pred - spread, 1)),
                        "upper_bound": round(pred + spread, 1),
                        "baseline_daily_avg": round(mu, 1),
                        "scenario": "Surge Simulation" if surge_mult > 1.0 else "Baseline",
                        "model_version": "v1 (XGBoost Baseline)",
                    }
                )

    # 4. Inventory across 6 warehouses & 20 SKUs
    inventory: List[Dict[str, Any]] = []
    stock_by_med_region: Dict[tuple, int] = {}
    low_stock_pairs = {
        ("MED-003", "Bengaluru"),
        ("MED-007", "Mumbai"),
        ("MED-012", "Hyderabad"),
        ("MED-015", "Bengaluru"),
        ("MED-002", "Mumbai"),
        ("MED-018", "Hyderabad"),
    }
    for m_idx, med in enumerate(MEDICINES):
        supplier = SUPPLIERS[m_idx % len(SUPPLIERS)]
        for region in REGIONS:
            wh_list = WAREHOUSES_BY_REGION[region]
            daily = base_demand[(med, region)]
            total_target = daily * (rng.uniform(2.2, 4.4) if (med, region) in low_stock_pairs else rng.uniform(11.0, 26.0))
            stock_sum = 0
            for w_idx, wh in enumerate(wh_list):
                share = 0.56 if w_idx == 0 else 0.44
                avail = max(15, int(round(total_target * share)))
                reserved = int(round(avail * rng.uniform(0.05, 0.14)))
                safety = int(round(daily * 4.5 * share))
                stock_sum += avail
                inventory.append(
                    {
                        "medicine_id": med,
                        "region": region,
                        "warehouse_id": wh,
                        "supplier_id": supplier,
                        "available_stock": avail,
                        "reserved_stock": reserved,
                        "safety_stock": safety,
                        "days_of_cover": round(avail / max(daily * share, 1.0), 1),
                        "snapshot_date": SIMULATION_REFERENCE_DATE.isoformat(),
                    }
                )
            stock_by_med_region[(med, region)] = stock_sum

    # 5. Projected shortage risk (cumulative horizon values explicitly flagged to prevent double-counting)
    shortage_records: List[Dict[str, Any]] = []
    forecast_by_pair: Dict[tuple, List[Dict[str, Any]]] = {}
    for row in forecasts:
        forecast_by_pair.setdefault((row["medicine_id"], row["region"]), []).append(row)

    for (med, region), pair_forecasts in sorted(forecast_by_pair.items()):
        pair_forecasts.sort(key=lambda x: x["forecast_date"])
        running_stock = float(stock_by_med_region[(med, region)])
        cumulative_shortage = 0.0
        first_shortage_date = None
        for f in pair_forecasts:
            running_stock -= f["predicted_demand"]
            if running_stock < 0:
                if first_shortage_date is None:
                    first_shortage_date = f["forecast_date"]
                cumulative_shortage = round(abs(running_stock), 1)
                shortage_records.append(
                    {
                        "medicine_id": med,
                        "region": region,
                        "expected_shortage_date": f["forecast_date"],
                        "first_shortage_date": first_shortage_date,
                        "horizon_day": f["horizon_day"],
                        "shortage_qty": cumulative_shortage,
                        "is_cumulative_shortage": True,
                        "projected_stock_balance": round(running_stock, 1),
                        "available_stock_ref": stock_by_med_region[(med, region)],
                        "risk_score": round(min(0.99, 0.45 + (cumulative_shortage / 600.0)), 2),
                    }
                )

    # 6. Inventory redistribution recommendations (strictly advisory, pending human approval)
    transfers: List[Dict[str, Any]] = [
        {
            "transfer_id": "TRF-2025-001",
            "medicine_id": "MED-003",
            "source_region": "Hyderabad",
            "source_warehouse": "WH-HYD-01",
            "destination_region": "Bengaluru",
            "destination_warehouse": "WH-BLR-01",
            "recommended_transfer_qty": 260,
            "approval_status": "Pending Approval",
            "rationale": "Projected 7-day deficit in Bengaluru with surplus cover in Hyderabad",
        },
        {
            "transfer_id": "TRF-2025-002",
            "medicine_id": "MED-007",
            "source_region": "Bengaluru",
            "source_warehouse": "WH-BLR-02",
            "destination_region": "Mumbai",
            "destination_warehouse": "WH-MUM-01",
            "recommended_transfer_qty": 310,
            "approval_status": "Pending Approval",
            "rationale": "Demand surge simulation in Mumbai exceeding warehouse safety buffer",
        },
        {
            "transfer_id": "TRF-2025-003",
            "medicine_id": "MED-012",
            "source_region": "Mumbai",
            "source_warehouse": "WH-MUM-02",
            "destination_region": "Hyderabad",
            "destination_warehouse": "WH-HYD-01",
            "recommended_transfer_qty": 190,
            "approval_status": "Pending Approval",
            "rationale": "Regional rebalance before expected stockout window",
        },
        {
            "transfer_id": "TRF-2025-004",
            "medicine_id": "MED-015",
            "source_region": "Hyderabad",
            "source_warehouse": "WH-HYD-02",
            "destination_region": "Bengaluru",
            "destination_warehouse": "WH-BLR-02",
            "recommended_transfer_qty": 175,
            "approval_status": "Pending Approval",
            "rationale": "Advisory lateral transfer to preserve minimum safety cover",
        },
        {
            "transfer_id": "TRF-2025-005",
            "medicine_id": "MED-002",
            "source_region": "Bengaluru",
            "source_warehouse": "WH-BLR-01",
            "destination_region": "Mumbai",
            "destination_warehouse": "WH-MUM-02",
            "recommended_transfer_qty": 140,
            "approval_status": "Pending Approval",
            "rationale": "Low cover detected relative to reference date baseline",
        },
    ]

    # 7. Expiry risk batches (relative to simulation reference date 2025-12-31)
    expiry_records: List[Dict[str, Any]] = []
    batch_offsets = [14, 22, 29, 38, 46, 54, 67, 75, 84, 96, 118, 145, 21, 49, 72, 108, 33, 61]
    for i, offset in enumerate(batch_offsets):
        med = MEDICINES[i % len(MEDICINES)]
        region = REGIONS[i % len(REGIONS)]
        wh = WAREHOUSES_BY_REGION[region][i % 2]
        exp_date = SIMULATION_REFERENCE_DATE + timedelta(days=offset)
        units = rng.randint(45, 290)
        expiry_records.append(
            {
                "batch_id": f"BAT-2025-{i + 1:03d}",
                "medicine_id": med,
                "region": region,
                "warehouse_id": wh,
                "expiry_date": exp_date.isoformat(),
                "days_to_expiry": offset,
                "units_at_risk": units,
            }
        )

    # 8. DataOps quality metrics (Bronze -> Silver -> Quarantine -> Gold)
    bronze_rows = len(historical_sales) + 412  # synthetic raw ingestion including rejected records
    quarantine_rows = 412
    silver_rows = len(historical_sales)
    quarantine_reasons = [
        {"reason": "Negative or zero units_sold", "count": 148},
        {"reason": "Null medicine_id or region", "count": 109},
        {"reason": "Duplicate (date, medicine_id, region) key", "count": 94},
        {"reason": "Invalid or future transaction date format", "count": 61},
    ]

    # 9. Model predictions (30-day validation slice ending on reference date: actual vs predicted)
    actual_vs_predicted: List[Dict[str, Any]] = []
    for d in range(30):
        cur_date = SIMULATION_REFERENCE_DATE - timedelta(days=29 - d)
        is_surge_window = d >= 22
        date_str = cur_date.isoformat()
        for med in MEDICINES[:6]:
            for region in REGIONS:
                base = base_demand[(med, region)]
                actual = round(base * (1.36 if is_surge_window else 1.0) * rng.uniform(0.92, 1.08), 1)
                err_band = rng.uniform(-0.18, 0.14) if is_surge_window else rng.uniform(-0.08, 0.08)
                pred = round(max(1.0, actual * (1.0 + err_band)), 1)
                actual_vs_predicted.append(
                    {
                        "date": date_str,
                        "medicine_id": med,
                        "region": region,
                        "actual_demand": actual,
                        "predicted_demand": pred,
                        "scenario": "Simulated Surge" if is_surge_window else "Normal",
                        "model_version": "v1",
                    }
                )

    # 10. Model monitoring timeline (normal vs simulated demand surge)
    monitoring_series: List[Dict[str, Any]] = [
        {"date": "2025-12-03", "scenario": "Normal", "model_version": "v1", "mae": 4.21, "rmse": 5.64, "wape": 7.8, "retrain_decision": "No Action"},
        {"date": "2025-12-10", "scenario": "Normal", "model_version": "v1", "mae": 4.48, "rmse": 5.91, "wape": 8.2, "retrain_decision": "No Action"},
        {"date": "2025-12-17", "scenario": "Normal", "model_version": "v1", "mae": 4.63, "rmse": 6.08, "wape": 8.5, "retrain_decision": "No Action"},
        {"date": "2025-12-24", "scenario": "Simulated Surge", "model_version": "v1", "mae": 8.12, "rmse": 10.45, "wape": 14.9, "retrain_decision": "Trigger Retraining"},
        {"date": "2025-12-28", "scenario": "Simulated Surge", "model_version": "v1", "mae": 9.36, "rmse": 11.88, "wape": 16.4, "retrain_decision": "Evaluate Candidate v2"},
        {"date": "2025-12-31", "scenario": "Simulated Surge", "model_version": "v1", "mae": 4.89, "rmse": 6.37, "wape": 8.9, "retrain_decision": "Baseline v1 Active"},
    ]

    # 11. Rollback events (verification status explicitly tracked)
    rollback_events: List[Dict[str, Any]] = [
        {
            "event_id": "RBK-2025-001",
            "timestamp": "2025-12-29T14:22:00Z",
            "from_version": "Candidate v2 (demo simulation)",
            "to_version": "v1 (XGBoost Baseline)",
            "trigger_reason": "Simulated post-retrain WAPE gate check did not outperform baseline v1",
            "verification_status": "Verified (Offline Demo)",
            "verified": True,
            "note": "Offline demo record illustrating rollback gate verification; live workspace status requires Databricks connection.",
        }
    ]

    return {
        "reference_date": SIMULATION_REFERENCE_DATE.isoformat(),
        "forecast_start": (SIMULATION_REFERENCE_DATE + timedelta(days=1)).isoformat(),
        "forecast_end": (SIMULATION_REFERENCE_DATE + timedelta(days=FORECAST_DAYS)).isoformat(),
        "medicines": MEDICINES,
        "regions": REGIONS,
        "warehouses": WAREHOUSES,
        "suppliers": suppliers,
        "historical_sales": historical_sales,
        "forecasts": forecasts,
        "inventory": inventory,
        "shortage_records": shortage_records,
        "transfers": transfers,
        "expiry_records": expiry_records,
        "actual_vs_predicted": actual_vs_predicted,
        "monitoring_series": monitoring_series,
        "rollback_events": rollback_events,
        "data_quality": {
            "bronze_rows": bronze_rows,
            "silver_rows": silver_rows,
            "quarantine_rows": quarantine_rows,
            "quarantine_reasons": quarantine_reasons,
        },
    }
