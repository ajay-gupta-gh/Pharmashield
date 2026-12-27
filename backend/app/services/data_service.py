from __future__ import annotations

import logging
import math
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.cache import TTLCache
from app.config import Settings
from app.db import EXPECTED_TABLES, DatabricksClient, sanitize_error
from app.demo_data import build_demo_dataset
from app.snapshot import SnapshotClient
from app.schemas import (
    ArchitectureResponse,
    DataProvenance,
    DataQualityResponse,
    ExpiryResponse,
    FiltersResponse,
    ForecastsResponse,
    HealthResponse,
    InventoryResponse,
    ModelPerformanceResponse,
    MonitoringResponse,
    OverviewResponse,
    RollbackResponse,
    ShortagesResponse,
    SuppliersResponse,
    TableStatus,
    TransfersResponse,
)
from app.services.column_mapper import pick, resolve_schema
from app.services.governance import review_registry
from app.services.prototype_analytics import build_inventory_plan, estimate_error_bands
from app.services.risk_engine import (
    SUPPLIER_RULES,
    classify_expiry_severity,
    classify_shortage_severity,
    detect_demand_surge,
    evaluate_model_health,
    evaluate_supplier_risk,
    normalize_rate,
)

logger = logging.getLogger(__name__)

# Metadata strictly mirroring the existing Azure Databricks workspace described by the user
EXISTING_NOTEBOOKS = [
    {"id": "01", "name": "01_data_generation", "stage": "Bronze / Ingestion", "description": "Generates 365 days of synthetic pharmaceutical sales, inventory, and supplier records across 20 SKUs, 3 regions, 6 warehouses, and 5 suppliers."},
    {"id": "02", "name": "02_data_validation", "stage": "Quality Gate", "description": "Validates incoming records and routes invalid rows into pharmashield.quarantine.sales."},
    {"id": "03", "name": "03_medallion_pipeline", "stage": "Medallion ETL", "description": "Maintains Bronze -> Silver -> Gold Delta Lake tables in Unity Catalog."},
    {"id": "04", "name": "04_feature_engineering", "stage": "Feature Store", "description": "Builds time-series and lag features in pharmashield.gold.forecasting_features."},
    {"id": "05", "name": "05_model_training", "stage": "ML Training", "description": "Trains baseline XGBoost demand forecasting model and registers pharmashield.ml.demand_forecast (Version 1)."},
    {"id": "06", "name": "06_shortage_prediction", "stage": "Risk Analytics", "description": "Projects 7-day demand forecasts and shortage risks into Gold tables."},
    {"id": "07", "name": "07_inventory_optimization", "stage": "Advisory Optimization", "description": "Generates lateral redistribution recommendations and batch expiry risk tables."},
    {"id": "08", "name": "08_model_monitoring", "stage": "MLOps Monitoring", "description": "Tracks forecast error metrics (MAE, RMSE, WAPE) and drift across normal vs surge windows."},
    {"id": "09", "name": "09_automated_retraining", "stage": "Conditional Retraining", "description": "Evaluates performance degradation thresholds to decide whether retraining should trigger."},
    {"id": "10", "name": "10_model_rollback", "stage": "Safety & Rollback", "description": "Logs rollback events and restores stable baseline version when candidate checks fail."},
]

PROJECT_PHASES = [
    {"phase": "Phase 1 (Implemented)", "status": "complete", "items": ["Azure Databricks Medallion Pipeline (Bronze/Silver/Quarantine/Gold)", "XGBoost Baseline Model (pharmashield.ml.demand_forecast v1)", "Lakeflow Job: PharmaShield_AI_Demo_Workflow", "Read-Only FastAPI + React/ECharts Control Center"]},
    {"phase": "Phase 2 (Planned / Future)", "status": "planned", "items": ["External CDSCO / IDSP data ingestion", "Real regulatory qualification & audit evidence integration"]},
    {"phase": "Phase 3 (Planned / Future)", "status": "planned", "items": ["Generative AI Supply Chain Copilot", "Advanced autonomous recovery with formal human-in-the-loop approvals"]},
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_float(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return None


def _to_int(val: Any) -> Optional[int]:
    f = _to_float(val)
    return int(round(f)) if f is not None else None


def _to_str(val: Any) -> Optional[str]:
    if val is None:
        return None
    s = str(val).strip()
    return s if s else None


def _matches_date(val: Optional[str], date_from: Optional[str], date_to: Optional[str]) -> bool:
    if not date_from and not date_to:
        return True
    if not val:
        return False
    iso_day = str(val)[:10]
    if date_from and iso_day < date_from:
        return False
    if date_to and iso_day > date_to:
        return False
    return True


def _compute_regression_metrics(pairs: List[Tuple[float, float]]) -> Dict[str, Optional[float]]:
    if not pairs:
        return {"mae": None, "rmse": None, "wape": None}
    n = len(pairs)
    abs_errs = [abs(a - p) for a, p in pairs]
    sq_errs = [(a - p) ** 2 for a, p in pairs]
    sum_abs_actual = sum(abs(a) for a, _ in pairs)
    mae = sum(abs_errs) / n
    rmse = math.sqrt(sum(sq_errs) / n)
    wape = (sum(abs_errs) / sum_abs_actual * 100.0) if sum_abs_actual > 0 else None
    return {
        "mae": round(mae, 2),
        "rmse": round(rmse, 2),
        "wape": round(wape, 2) if wape is not None else None,
    }


def _deduplicate_cumulative_shortages(records: List[Dict[str, Any]]) -> Tuple[float, List[Dict[str, Any]]]:
    """
    Prevent double-counting cumulative shortage quantities across multiple forecast days.
    For each (medicine_id, region), retain the peak cumulative shortage quantity and the
    earliest expected shortage date.
    """
    grouped: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for rec in records:
        med = str(rec.get("medicine_id") or "UNKNOWN")
        reg = str(rec.get("region") or "UNKNOWN")
        key = (med, reg)
        qty = _to_float(rec.get("shortage_qty")) or 0.0
        cur_date = _to_str(rec.get("first_shortage_date") or rec.get("expected_shortage_date"))
        if key not in grouped:
            grouped[key] = {
                "medicine_id": med,
                "region": reg,
                "peak_shortage_qty": qty,
                "first_shortage_date": cur_date,
                "latest_horizon_date": _to_str(rec.get("expected_shortage_date")),
                "risk_score": _to_float(rec.get("risk_score")),
                "severity": rec.get("severity") or "Low",
            }
        else:
            existing = grouped[key]
            if qty > existing["peak_shortage_qty"]:
                existing["peak_shortage_qty"] = qty
                existing["latest_horizon_date"] = _to_str(rec.get("expected_shortage_date"))
            if cur_date and (not existing["first_shortage_date"] or cur_date < existing["first_shortage_date"]):
                existing["first_shortage_date"] = cur_date
            if _to_float(rec.get("risk_score")) is not None:
                prev_score = _to_float(existing.get("risk_score")) or 0.0
                existing["risk_score"] = max(prev_score, float(rec["risk_score"]))
            sev_order = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1, "Unknown": 0}
            if sev_order.get(rec.get("severity", "Low"), 0) > sev_order.get(existing["severity"], 0):
                existing["severity"] = rec.get("severity", "Low")

    items = list(grouped.values())
    total_unique = round(sum(item["peak_shortage_qty"] for item in items), 1)
    return total_unique, items


class PharmaShieldDataService:
    """Unified read-only data service for Azure Databricks SQL and offline demo mode."""

    def __init__(self, settings: Settings, cache: Optional[TTLCache] = None) -> None:
        self.settings = settings
        self._mode = settings.effective_mode
        self.cache = cache or TTLCache(ttl_seconds=settings.cache_ttl_seconds)
        self.db = SnapshotClient(settings) if self.mode == "snapshot" else DatabricksClient(settings, self.cache)
        self._demo_cache: Optional[Dict[str, Any]] = None

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def is_live(self) -> bool:
        return self.mode == "live"

    def _demo(self) -> Dict[str, Any]:
        if self._demo_cache is None:
            self._demo_cache = build_demo_dataset()
        return self._demo_cache

    def _config_instructions(self) -> List[str]:
        if self.settings.databricks_credentials_present:
            return []
        return [
            "Copy .env.example to .env in the project root.",
            "Set DATABRICKS_SERVER_HOSTNAME=adb-7405608494492851.11.azuredatabricks.net",
            "Set DATABRICKS_HTTP_PATH=/sql/1.0/warehouses/<your-sql-warehouse-id>",
            "Set DATABRICKS_TOKEN=<your-read-only-personal-access-token>",
            "Restart the backend (PHARMASHIELD_DATA_MODE=auto switches to live mode automatically).",
        ]

    def _provenance(
        self,
        tables_queried: Optional[List[str]] = None,
        missing_tables: Optional[List[str]] = None,
        unavailable_fields: Optional[List[str]] = None,
        reference_date: Optional[str] = None,
        forecast_horizon_label: Optional[str] = None,
        notice: Optional[str] = None,
    ) -> DataProvenance:
        if self.mode == "snapshot":
            return DataProvenance(
                mode="snapshot",
                is_live=False,
                source_label="Local Databricks snapshot",
                exported_at=self.db.exported_at,
                reference_date=reference_date or self.db.reference_date,
                forecast_horizon_label=forecast_horizon_label,
                notice=self.db.error or "Exported Databricks prototype data. All queries run locally.",
                tables_queried=tables_queried or [],
                missing_tables=missing_tables or [],
                unavailable_fields=unavailable_fields or [],
                generated_at=_utc_now_iso(),
            )
        if self.is_live:
            return DataProvenance(
                mode="live",
                is_live=True,
                is_synthetic_data=True,
                source_label=f"Azure Databricks Unity Catalog ({self.settings.databricks_catalog})",
                reference_date=reference_date,
                forecast_horizon_label=forecast_horizon_label,
                notice=notice or "Connected read-only to Azure Databricks. Underlying prototype data is synthetic.",
                tables_queried=tables_queried or [],
                missing_tables=missing_tables or [],
                unavailable_fields=unavailable_fields or [],
                advisory_only=True,
                generated_at=_utc_now_iso(),
            )
        demo = self._demo()
        ref = reference_date or demo["reference_date"]
        return DataProvenance(
            mode="demo",
            is_live=False,
            is_synthetic_data=True,
            source_label="Offline synthetic demo",
            reference_date=ref,
            forecast_horizon_label=forecast_horizon_label
            or f"7-day horizon ({demo['forecast_start']} to {demo['forecast_end']}) relative to {ref}",
            notice=notice
            or "Generated synthetic prototype data for local development.",
            tables_queried=tables_queried or [],
            missing_tables=missing_tables or [],
            unavailable_fields=unavailable_fields or [],
            advisory_only=True,
            generated_at=_utc_now_iso(),
        )

    # ------------------------------------------------------------------
    # HEALTH & METADATA
    # ------------------------------------------------------------------
    def get_health(self) -> HealthResponse:
        if self.mode == "snapshot":
            return HealthResponse(
                status="degraded" if self.db.error else "ok",
                app_version=self.settings.app_version,
                mode="snapshot",
                is_live=False,
                databricks_configured=self.settings.databricks_credentials_present,
                databricks_connected=False,
                snapshot_loaded=not bool(self.db.error),
                snapshot_exported_at=self.db.exported_at,
                catalog=self.settings.databricks_catalog,
                cache=self.cache.stats(),
                connection_error=self.db.error,
                reference_date=self.db.reference_date,
                checked_at=_utc_now_iso(),
            )
        if self.is_live:
            select_1_ok, err = self.db.test_select_1()
            return HealthResponse(
                status="ok" if select_1_ok else "degraded",
                app_version=self.settings.app_version,
                mode="live",
                is_live=True,
                databricks_configured=self.settings.databricks_credentials_present,
                databricks_connected=bool(select_1_ok),
                select_1_ok=select_1_ok,
                missing_env_vars=self.settings.missing_env_vars,
                catalog=self.settings.databricks_catalog,
                server_hostname=self.settings.databricks_server_hostname if self.settings.has_hostname else None,
                cache=self.cache.stats(),
                configuration_instructions=self._config_instructions(),
                connection_error=err,
                reference_date=None,
                checked_at=_utc_now_iso(),
            )

        demo = self._demo()
        return HealthResponse(
            status="ok",
            app_version=self.settings.app_version,
            mode="demo",
            is_live=False,
            databricks_configured=self.settings.databricks_credentials_present,
            databricks_connected=False,
            select_1_ok=None,
            missing_env_vars=self.settings.missing_env_vars,
            catalog=self.settings.databricks_catalog,
            server_hostname=self.settings.databricks_server_hostname if self.settings.has_hostname else None,
            cache=self.cache.stats(),
            configuration_instructions=self._config_instructions(),
            connection_error=None,
            reference_date=demo["reference_date"],
            checked_at=_utc_now_iso(),
        )

    def get_filters(self) -> FiltersResponse:
        if self.mode == "demo":
            demo = self._demo()
            dates = sorted({r["date"] for r in demo["historical_sales"]})
            return FiltersResponse(
                provenance=self._provenance(tables_queried=["offline:demo_dataset"]),
                medicines=demo["medicines"],
                regions=demo["regions"],
                warehouses=demo["warehouses"],
                suppliers=[s["supplier_id"] for s in demo["suppliers"]],
                date_range={"min": dates[0] if dates else None, "max": dates[-1] if dates else None},
                forecast_date_range={"min": demo["forecast_start"], "max": demo["forecast_end"]},
            )

        medicines: set = set()
        regions: set = set()
        warehouses: set = set()
        suppliers: set = set()
        hist_dates: List[str] = []
        fcst_dates: List[str] = []
        queried: List[str] = []
        missing: List[str] = []

        for schema, tbl in (("gold", "inventory_summary"), ("silver", "inventory"), ("gold", "demand_forecasts"), ("silver", "suppliers"), ("silver", "sales")):
            rows, cols, err = self.db.fetch_table_rows(schema, tbl, limit=50000)
            full_name = self.db.display_table_name(schema, tbl)
            if err:
                missing.append(full_name)
                continue
            queried.append(full_name)
            mapping = resolve_schema(cols, ("medicine_id", "region", "warehouse_id", "supplier_id", "date", "forecast_date"))
            for r in rows:
                m = _to_str(pick(r, mapping, "medicine_id"))
                rg = _to_str(pick(r, mapping, "region"))
                wh = _to_str(pick(r, mapping, "warehouse_id"))
                sp = _to_str(pick(r, mapping, "supplier_id"))
                if m:
                    medicines.add(m)
                if rg:
                    regions.add(rg)
                if wh:
                    warehouses.add(wh)
                if sp:
                    suppliers.add(sp)
                if tbl == "sales":
                    d = _to_str(pick(r, mapping, "date"))
                    if d:
                        hist_dates.append(d[:10])
                elif tbl == "demand_forecasts":
                    fd = _to_str(pick(r, mapping, "forecast_date"))
                    if fd:
                        fcst_dates.append(fd[:10])

        hist_dates.sort()
        fcst_dates.sort()
        ref_date = hist_dates[-1] if hist_dates else None
        return FiltersResponse(
            provenance=self._provenance(tables_queried=queried, missing_tables=missing, reference_date=ref_date),
            medicines=sorted(medicines),
            regions=sorted(regions),
            warehouses=sorted(warehouses),
            suppliers=sorted(suppliers),
            date_range={"min": hist_dates[0] if hist_dates else None, "max": hist_dates[-1] if hist_dates else None},
            forecast_date_range={"min": fcst_dates[0] if fcst_dates else None, "max": fcst_dates[-1] if fcst_dates else None},
        )

    # ------------------------------------------------------------------
    # FORECASTS
    # ------------------------------------------------------------------
    def get_forecasts(
        self,
        medicine_id: Optional[str] = None,
        region: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> ForecastsResponse:
        filters = {"medicine_id": medicine_id, "region": region, "date_from": date_from, "date_to": date_to}
        warnings: List[str] = []

        if self.mode == "demo":
            demo = self._demo()
            ref_date = demo["reference_date"]
            hist_rows = [
                r for r in demo["historical_sales"]
                if (not medicine_id or r["medicine_id"] == medicine_id)
                and (not region or r["region"] == region)
                and _matches_date(r["date"], date_from, date_to)
            ]
            # Default to last 60 days for clean chart readability when no date range is specified
            if not date_from and not date_to:
                cutoff_dates = sorted({r["date"] for r in hist_rows})[-60:]
                if cutoff_dates:
                    min_keep = cutoff_dates[0]
                    hist_rows = [r for r in hist_rows if r["date"] >= min_keep]

            fcst_rows = [
                r for r in demo["forecasts"]
                if (not medicine_id or r["medicine_id"] == medicine_id)
                and (not region or r["region"] == region)
            ]
            hist_by_date: Dict[str, float] = defaultdict(float)
            for r in hist_rows:
                hist_by_date[r["date"]] += float(r["units_sold"])
            historical = [{"date": d, "actual_demand": round(v, 1)} for d, v in sorted(hist_by_date.items())]

            # Surge detection per (medicine_id, region)
            fcst_pairs: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
            for r in fcst_rows:
                fcst_pairs[(r["medicine_id"], r["region"])].append(r)

            surge_alerts: List[Dict[str, Any]] = []
            for (med, reg), grp in sorted(fcst_pairs.items()):
                base_avg = float(grp[0]["baseline_daily_avg"])
                fcst_avg = sum(float(x["predicted_demand"]) for x in grp) / max(len(grp), 1)
                det = detect_demand_surge(base_avg, fcst_avg, threshold_pct=25.0)
                if det["is_surge"]:
                    surge_alerts.append(
                        {
                            "medicine_id": med,
                            "region": reg,
                            "baseline_daily_avg": round(base_avg, 1),
                            "forecast_daily_avg": round(fcst_avg, 1),
                            "change_pct": det["change_pct"],
                            "status": det["status"],
                        }
                    )

            total_fcst = round(sum(float(r["predicted_demand"]) for r in fcst_rows), 1)
            hist_avg_daily = (
                round(sum(x["actual_demand"] for x in historical) / len(historical), 1)
                if historical
                else None
            )
            fcst_by_date: Dict[str, Dict[str, float]] = defaultdict(lambda: {"predicted": 0.0, "lower": 0.0, "upper": 0.0})
            for r in fcst_rows:
                b = fcst_by_date[r["forecast_date"]]
                b["predicted"] += float(r["predicted_demand"])
                b["lower"] += float(r["lower_bound"])
                b["upper"] += float(r["upper_bound"])

            daily_forecasts = [
                {
                    "forecast_date": d,
                    "predicted_demand": round(vals["predicted"], 1),
                    "lower_bound": round(vals["lower"], 1),
                    "upper_bound": round(vals["upper"], 1),
                }
                for d, vals in sorted(fcst_by_date.items())
            ]

            return ForecastsResponse(
                provenance=self._provenance(tables_queried=["offline:historical_sales", "offline:demand_forecasts"]),
                filters_applied=filters,
                warnings=warnings,
                summary={
                    "reference_date": ref_date,
                    "forecast_window": f"{demo['forecast_start']} to {demo['forecast_end']}",
                    "horizon_days": 7,
                    "total_7d_predicted_demand": total_fcst,
                    "historical_avg_daily_demand": hist_avg_daily,
                    "surge_alerts_count": len(surge_alerts),
                    "model_name": "pharmashield.ml.demand_forecast (XGBoost v1 Baseline)",
                },
                historical=historical,
                forecasts=daily_forecasts,
                demand_surge_alerts=surge_alerts,
            )

        # LIVE DATABRICKS MODE
        queried: List[str] = []
        missing: List[str] = []
        sales_rows, sales_cols, sales_err = self.db.fetch_table_rows("silver", "sales", limit=50000)
        fcst_rows, fcst_cols, fcst_err = self.db.fetch_table_rows("gold", "demand_forecasts", limit=10000)

        if sales_err:
            missing.append(self.db.display_table_name("silver", "sales"))
            warnings.append(sales_err)
        else:
            queried.append(self.db.display_table_name("silver", "sales"))

        if fcst_err:
            missing.append(self.db.display_table_name("gold", "demand_forecasts"))
            warnings.append(fcst_err)
        else:
            queried.append(self.db.display_table_name("gold", "demand_forecasts"))

        s_map = resolve_schema(sales_cols, ("date", "medicine_id", "region", "demand"))
        f_map = resolve_schema(fcst_cols, ("forecast_date", "medicine_id", "region", "predicted_demand", "lower_bound", "upper_bound"))

        hist_by_date: Dict[str, float] = defaultdict(float)
        hist_pair_vals: Dict[Tuple[str, str], List[float]] = defaultdict(list)
        all_hist_dates: List[str] = []

        for r in sales_rows:
            med = _to_str(pick(r, s_map, "medicine_id"))
            reg = _to_str(pick(r, s_map, "region"))
            dt = _to_str(pick(r, s_map, "date"))
            qty = _to_float(pick(r, s_map, "demand"))
            if dt:
                all_hist_dates.append(dt[:10])
            if medicine_id and med != medicine_id:
                continue
            if region and reg != region:
                continue
            if not _matches_date(dt, date_from, date_to):
                continue
            if dt and qty is not None:
                hist_by_date[dt[:10]] += qty
                if med and reg:
                    hist_pair_vals[(med, reg)].append(qty)

        sorted_hist_dates = sorted(hist_by_date.keys())
        if not date_from and not date_to and len(sorted_hist_dates) > 60:
            sorted_hist_dates = sorted_hist_dates[-60:]
        historical = [{"date": d, "actual_demand": round(hist_by_date[d], 1)} for d in sorted_hist_dates]

        fcst_by_date: Dict[str, Dict[str, float]] = defaultdict(lambda: {"predicted": 0.0, "lower": 0.0, "upper": 0.0, "bounded_rows": 0, "rows": 0})
        fcst_pair_vals: Dict[Tuple[str, str], List[float]] = defaultdict(list)
        for r in fcst_rows:
            med = _to_str(pick(r, f_map, "medicine_id"))
            reg = _to_str(pick(r, f_map, "region"))
            fd = _to_str(pick(r, f_map, "forecast_date"))
            pred = _to_float(pick(r, f_map, "predicted_demand"))
            lo = _to_float(pick(r, f_map, "lower_bound"))
            hi = _to_float(pick(r, f_map, "upper_bound"))
            if medicine_id and med != medicine_id:
                continue
            if region and reg != region:
                continue
            if fd and pred is not None:
                d_key = fd[:10]
                fcst_by_date[d_key]["predicted"] += pred
                fcst_by_date[d_key]["rows"] += 1
                if lo is not None and hi is not None:
                    fcst_by_date[d_key]["lower"] += lo
                    fcst_by_date[d_key]["upper"] += hi
                    fcst_by_date[d_key]["bounded_rows"] += 1
                if med and reg:
                    fcst_pair_vals[(med, reg)].append(pred)

        daily_forecasts = [
            {
                "forecast_date": d,
                "predicted_demand": round(vals["predicted"], 1),
                "lower_bound": round(vals["lower"], 1) if vals["bounded_rows"] == vals["rows"] else None,
                "upper_bound": round(vals["upper"], 1) if vals["bounded_rows"] == vals["rows"] else None,
            }
            for d, vals in sorted(fcst_by_date.items())
        ]

        surge_alerts: List[Dict[str, Any]] = []
        for pair, f_vals in sorted(fcst_pair_vals.items()):
            h_vals = hist_pair_vals.get(pair, [])
            if not h_vals or not f_vals:
                continue
            base_avg = sum(h_vals) / len(h_vals)
            fcst_avg = sum(f_vals) / len(f_vals)
            det = detect_demand_surge(base_avg, fcst_avg)
            if det["is_surge"]:
                surge_alerts.append(
                    {
                        "medicine_id": pair[0],
                        "region": pair[1],
                        "baseline_daily_avg": round(base_avg, 1),
                        "forecast_daily_avg": round(fcst_avg, 1),
                        "change_pct": det["change_pct"],
                        "status": det["status"],
                    }
                )

        ref_date = max(all_hist_dates) if all_hist_dates else None
        fcst_window = (
            f"{daily_forecasts[0]['forecast_date']} to {daily_forecasts[-1]['forecast_date']}"
            if daily_forecasts
            else None
        )
        total_fcst = round(sum(x["predicted_demand"] for x in daily_forecasts), 1) if daily_forecasts else None
        hist_avg = round(sum(x["actual_demand"] for x in historical) / len(historical), 1) if historical else None

        uncertainty: Dict[str, Any] = {}
        if self.mode == "snapshot" and daily_forecasts and not any(row["lower_bound"] is not None for row in daily_forecasts):
            predictions, prediction_cols, prediction_error = self.db.fetch_table_rows("gold", "model_predictions", limit=50000)
            if not prediction_error:
                queried.append(self.db.display_table_name("gold", "model_predictions"))
                p_map = resolve_schema(prediction_cols, ("medicine_id", "region", "date", "actual_demand", "predicted_demand"))
                # Actual validation labels use the demand aliases (quantity in this export).
                actual_map = resolve_schema(prediction_cols, ("demand",))
                normalized = [{
                    "medicine_id": _to_str(pick(row, p_map, "medicine_id")), "region": _to_str(pick(row, p_map, "region")),
                    "date": _to_str(pick(row, p_map, "date")), "actual": pick(row, actual_map, "demand"),
                    "predicted": pick(row, p_map, "predicted_demand"),
                } for row in predictions]
                selected_forecasts = [{
                    "medicine_id": _to_str(pick(row, f_map, "medicine_id")), "region": _to_str(pick(row, f_map, "region")),
                    "forecast_date": _to_str(pick(row, f_map, "forecast_date")), "predicted_demand": pick(row, f_map, "predicted_demand"),
                } for row in fcst_rows
                    if (not medicine_id or _to_str(pick(row, f_map, "medicine_id")) == medicine_id)
                    and (not region or _to_str(pick(row, f_map, "region")) == region)]
                uncertainty = estimate_error_bands(normalized, selected_forecasts)
                bands = uncertainty.pop("bands")
                for row in daily_forecasts:
                    row.update(bands.get(row["forecast_date"], {}))

        return ForecastsResponse(
            provenance=self._provenance(
                tables_queried=queried,
                missing_tables=missing,
                reference_date=ref_date,
                forecast_horizon_label=f"Forecast window: {fcst_window}" if fcst_window else None,
                unavailable_fields=["forecast_intervals"] if any(row["lower_bound"] is None for row in daily_forecasts) else [],
            ),
            filters_applied=filters,
            warnings=warnings,
            uncertainty=uncertainty,
            recursive_validation=self.db.recursive_validation if self.mode == "snapshot" else {},
            summary={
                "reference_date": ref_date,
                "forecast_window": fcst_window,
                "horizon_days": len(daily_forecasts) if daily_forecasts else None,
                "total_7d_predicted_demand": total_fcst,
                "historical_avg_daily_demand": hist_avg,
                "surge_alerts_count": len(surge_alerts) if (not sales_err and not fcst_err) else None,
                "model_name": "pharmashield.ml.demand_forecast",
            },
            historical=historical,
            forecasts=daily_forecasts,
            demand_surge_alerts=surge_alerts,
        )

    # ------------------------------------------------------------------
    # SHORTAGES
    # ------------------------------------------------------------------
    def get_shortages(
        self,
        medicine_id: Optional[str] = None,
        region: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> ShortagesResponse:
        filters = {"medicine_id": medicine_id, "region": region, "date_from": date_from, "date_to": date_to}
        methodology = (
            "To prevent double-counting cumulative horizon shortages, KPI totals aggregate the peak "
            "shortage quantity once per unique (medicine_id, region) pair across the forecast window."
        )
        warnings: List[str] = []

        if self.mode == "demo":
            demo = self._demo()
            ref_date = datetime.fromisoformat(demo["reference_date"]).date()
            enriched: List[Dict[str, Any]] = []
            for r in demo["shortage_records"]:
                if medicine_id and r["medicine_id"] != medicine_id:
                    continue
                if region and r["region"] != region:
                    continue
                if not _matches_date(r["expected_shortage_date"], date_from, date_to):
                    continue
                days_out = (datetime.fromisoformat(r["expected_shortage_date"]).date() - ref_date).days
                sev = classify_shortage_severity(r["shortage_qty"], days_until_shortage=days_out)
                enriched.append(
                    {
                        "medicine_id": r["medicine_id"],
                        "region": r["region"],
                        "expected_shortage_date": r["expected_shortage_date"],
                        "first_shortage_date": r["first_shortage_date"],
                        "horizon_day": r["horizon_day"],
                        "shortage_qty": r["shortage_qty"],
                        "is_cumulative_shortage": True,
                        "projected_stock_balance": r["projected_stock_balance"],
                        "available_stock_ref": r["available_stock_ref"],
                        "risk_score": r["risk_score"],
                        "severity": sev,
                    }
                )
            total_unique, deduped = _deduplicate_cumulative_shortages(enriched)
            reg_totals: Dict[str, float] = defaultdict(float)
            sev_counts: Counter = Counter()
            for item in deduped:
                reg_totals[item["region"]] += item["peak_shortage_qty"]
                sev_counts[item["severity"]] += 1

            return ShortagesResponse(
                provenance=self._provenance(tables_queried=["offline:shortage_risk"]),
                filters_applied=filters,
                warnings=warnings,
                methodology_note=methodology,
                summary={
                    "unique_sku_region_alerts": len(deduped),
                    "total_peak_shortage_units": total_unique,
                    "critical_alerts": sev_counts.get("Critical", 0),
                    "high_alerts": sev_counts.get("High", 0),
                    "raw_horizon_rows": len(enriched),
                },
                records=sorted(enriched, key=lambda x: (x["expected_shortage_date"], -(x["shortage_qty"] or 0))),
                by_region=[{"region": k, "shortage_qty": round(v, 1)} for k, v in sorted(reg_totals.items())],
                by_severity=[{"severity": s, "count": sev_counts.get(s, 0)} for s in ("Critical", "High", "Medium", "Low")],
            )

        rows, cols, err = self.db.fetch_table_rows("gold", "shortage_risk", limit=10000)
        full_name = self.db.display_table_name("gold", "shortage_risk")
        if err:
            return ShortagesResponse(
                provenance=self._provenance(missing_tables=[full_name]),
                filters_applied=filters,
                warnings=[err],
                methodology_note=methodology,
                summary={
                    "unique_sku_region_alerts": None,
                    "total_peak_shortage_units": None,
                    "critical_alerts": None,
                    "high_alerts": None,
                    "raw_horizon_rows": None,
                },
                records=[],
                by_region=[],
                by_severity=[],
            )

        mapping = resolve_schema(
            cols,
            ("medicine_id", "region", "shortage_date", "shortage_qty", "risk_level", "risk_score", "available_stock"),
        )
        enriched = []
        for r in rows:
            med = _to_str(pick(r, mapping, "medicine_id"))
            reg = _to_str(pick(r, mapping, "region"))
            dt = _to_str(pick(r, mapping, "shortage_date"))
            qty = _to_float(pick(r, mapping, "shortage_qty"))
            raw_sev = _to_str(pick(r, mapping, "risk_level"))
            score = _to_float(pick(r, mapping, "risk_score"))
            avail = _to_float(pick(r, mapping, "available_stock"))
            if medicine_id and med != medicine_id:
                continue
            if region and reg != region:
                continue
            if not _matches_date(dt, date_from, date_to):
                continue
            if qty is not None and qty <= 0:
                continue
            sev = classify_shortage_severity(qty, raw_severity=raw_sev)
            enriched.append(
                {
                    "medicine_id": med,
                    "region": reg,
                    "expected_shortage_date": dt[:10] if dt else None,
                    "first_shortage_date": dt[:10] if dt else None,
                    "shortage_qty": round(qty, 1) if qty is not None else None,
                    "is_cumulative_shortage": True,
                    "available_stock_ref": round(avail, 1) if avail is not None else None,
                    "risk_score": round(score, 3) if score is not None else None,
                    "severity": sev,
                }
            )

        total_unique, deduped = _deduplicate_cumulative_shortages(enriched)
        reg_totals: Dict[str, float] = defaultdict(float)
        sev_counts: Counter = Counter()
        for item in deduped:
            reg_totals[item["region"]] += item["peak_shortage_qty"]
            sev_counts[item["severity"]] += 1

        return ShortagesResponse(
            provenance=self._provenance(tables_queried=[full_name]),
            filters_applied=filters,
            warnings=warnings,
            methodology_note=methodology,
            summary={
                "unique_sku_region_alerts": len(deduped),
                "total_peak_shortage_units": total_unique,
                "critical_alerts": sev_counts.get("Critical", 0),
                "high_alerts": sev_counts.get("High", 0),
                "raw_horizon_rows": len(enriched),
            },
            records=sorted(
                enriched,
                key=lambda x: (x["expected_shortage_date"] or "9999-99-99", -(x["shortage_qty"] or 0)),
            ),
            by_region=[{"region": k, "shortage_qty": round(v, 1)} for k, v in sorted(reg_totals.items())],
            by_severity=[{"severity": s, "count": sev_counts.get(s, 0)} for s in ("Critical", "High", "Medium", "Low")],
        )

    # ------------------------------------------------------------------
    # INVENTORY
    # ------------------------------------------------------------------
    def get_inventory(
        self,
        medicine_id: Optional[str] = None,
        region: Optional[str] = None,
        warehouse_id: Optional[str] = None,
    ) -> InventoryResponse:
        filters = {"medicine_id": medicine_id, "region": region, "warehouse_id": warehouse_id}
        if self.mode == "demo":
            demo = self._demo()
            recs = [
                r for r in demo["inventory"]
                if (not medicine_id or r["medicine_id"] == medicine_id)
                and (not region or r["region"] == region)
                and (not warehouse_id or r["warehouse_id"] == warehouse_id)
            ]
            by_reg: Dict[str, int] = defaultdict(int)
            by_wh: Dict[str, Dict[str, Any]] = {}
            for r in recs:
                by_reg[r["region"]] += r["available_stock"]
                w = by_wh.setdefault(
                    r["warehouse_id"],
                    {"warehouse_id": r["warehouse_id"], "region": r["region"], "available_stock": 0, "reserved_stock": 0, "sku_count": 0},
                )
                w["available_stock"] += r["available_stock"]
                w["reserved_stock"] += r["reserved_stock"]
                w["sku_count"] += 1
            total_avail = sum(r["available_stock"] for r in recs)
            total_res = sum(r["reserved_stock"] for r in recs)
            low_cover = sum(1 for r in recs if r["days_of_cover"] < 5)
            return InventoryResponse(
                provenance=self._provenance(tables_queried=["offline:inventory_summary"]),
                filters_applied=filters,
                summary={
                    "total_available_stock": total_avail,
                    "total_reserved_stock": total_res,
                    "unique_medicines": len({r["medicine_id"] for r in recs}),
                    "warehouses_count": len(by_wh),
                    "low_cover_positions": low_cover,
                },
                by_region=[{"region": k, "available_stock": v} for k, v in sorted(by_reg.items())],
                by_warehouse=sorted(by_wh.values(), key=lambda x: x["warehouse_id"]),
                records=sorted(recs, key=lambda x: (x["days_of_cover"], x["medicine_id"])),
            )

        rows, cols, err = self.db.fetch_table_rows("silver", "inventory", limit=10000)
        full_name = self.db.display_table_name("silver", "inventory")
        if err:
            # Fallback read of silver.inventory if gold summary missing
            rows, cols, err2 = self.db.fetch_table_rows("gold", "inventory_summary", limit=10000)
            full_name = self.db.display_table_name("gold", "inventory_summary")
            if err2:
                return InventoryResponse(
                    provenance=self._provenance(missing_tables=[self.db.display_table_name("silver", "inventory"), full_name]),
                    filters_applied=filters,
                    warnings=[err, err2],
                    summary={
                        "total_available_stock": None,
                        "total_reserved_stock": None,
                        "unique_medicines": None,
                        "warehouses_count": None,
                        "low_cover_positions": None,
                    },
                    by_region=[],
                    by_warehouse=[],
                    records=[],
                )

        mapping = resolve_schema(
            cols,
            ("medicine_id", "region", "warehouse_id", "supplier_id", "available_stock", "reserved_stock", "safety_stock", "date"),
        )
        recs = []
        by_reg: Dict[str, float] = defaultdict(float)
        by_wh: Dict[str, Dict[str, Any]] = {}
        total_avail = 0.0
        total_res = 0.0
        has_reserved = mapping.get("reserved_stock") is not None

        for r in rows:
            med = _to_str(pick(r, mapping, "medicine_id"))
            reg = _to_str(pick(r, mapping, "region"))
            wh = _to_str(pick(r, mapping, "warehouse_id"))
            avail = _to_float(pick(r, mapping, "available_stock")) or 0.0
            res = _to_float(pick(r, mapping, "reserved_stock"))
            safety = _to_float(pick(r, mapping, "safety_stock"))
            if medicine_id and med != medicine_id:
                continue
            if region and reg != region:
                continue
            if warehouse_id and wh != warehouse_id:
                continue
            rec = {
                "medicine_id": med,
                "region": reg,
                "warehouse_id": wh or "Aggregate",
                "supplier_id": _to_str(pick(r, mapping, "supplier_id")),
                "available_stock": round(avail, 1),
                "reserved_stock": round(res, 1) if res is not None else None,
                "safety_stock": round(safety, 1) if safety is not None else None,
                "snapshot_date": _to_str(pick(r, mapping, "date")),
            }
            recs.append(rec)
            total_avail += avail
            if res is not None:
                total_res += res
            if reg:
                by_reg[reg] += avail
            wh_key = wh or reg or "Aggregate"
            w = by_wh.setdefault(
                wh_key,
                {"warehouse_id": wh_key, "region": reg, "available_stock": 0.0, "reserved_stock": 0.0 if has_reserved else None, "sku_count": 0},
            )
            w["available_stock"] = round(w["available_stock"] + avail, 1)
            if has_reserved and res is not None and w["reserved_stock"] is not None:
                w["reserved_stock"] = round(w["reserved_stock"] + res, 1)
            w["sku_count"] += 1

        planning: Dict[str, Any] = {}
        planning_tables = [full_name]
        if self.mode == "snapshot":
            forecast_rows, _, forecast_error = self.db.fetch_table_rows("gold", "demand_forecasts", limit=10000)
            supplier_rows, _, supplier_error = self.db.fetch_table_rows("silver", "suppliers", limit=10000)
            normalized_stock = [{
                "medicine_id": _to_str(pick(row, mapping, "medicine_id")), "region": _to_str(pick(row, mapping, "region")),
                "warehouse_id": _to_str(pick(row, mapping, "warehouse_id")), "available_stock": pick(row, mapping, "available_stock"),
                "snapshot_date": _to_str(pick(row, mapping, "date")),
            } for row in rows]
            if not forecast_error:
                planning_tables.append(self.db.display_table_name("gold", "demand_forecasts"))
                if not supplier_error:
                    planning_tables.append(self.db.display_table_name("silver", "suppliers"))
                planning = build_inventory_plan(normalized_stock, forecast_rows, supplier_rows if not supplier_error else [], self.db.reference_date)
                positions = [row for row in planning["positions"]
                             if (not medicine_id or row["medicine_id"] == medicine_id)
                             and (not region or row["region"] == region)
                             and (not warehouse_id or row["warehouse_id"] == warehouse_id)]
                planning.update(positions=positions, positions_estimated=len(positions),
                                reorder_candidates=sum(row["reorder_suggested"] is True for row in positions),
                                low_buffer_positions=sum(row["gross_stock"] < row["suggested_safety_stock"] for row in positions))
        return InventoryResponse(
            provenance=self._provenance(tables_queried=planning_tables),
            planning=planning,
            filters_applied=filters,
            summary={
                "total_available_stock": round(total_avail, 1),
                "total_reserved_stock": round(total_res, 1) if has_reserved else None,
                "unique_medicines": len({r["medicine_id"] for r in recs if r["medicine_id"]}),
                "warehouses_count": len(by_wh),
                "inventory_positions": len(recs),
                "low_cover_positions": sum(1 for r in recs if r["safety_stock"] is not None and r["available_stock"] < r["safety_stock"]) if mapping["safety_stock"] else None,
            },
            by_region=[{"region": k, "available_stock": round(v, 1)} for k, v in sorted(by_reg.items())],
            by_warehouse=sorted(by_wh.values(), key=lambda x: str(x["warehouse_id"])),
            records=recs[:500],
        )

    # ------------------------------------------------------------------
    # TRANSFERS
    # ------------------------------------------------------------------
    def get_transfers(
        self,
        medicine_id: Optional[str] = None,
        region: Optional[str] = None,
    ) -> TransfersResponse:
        filters = {"medicine_id": medicine_id, "region": region}
        if self.mode == "demo":
            demo = self._demo()
            recs = [
                r for r in demo["transfers"]
                if (not medicine_id or r["medicine_id"] == medicine_id)
                and (not region or r["source_region"] == region or r["destination_region"] == region)
            ]
            flow: Dict[Tuple[str, str], float] = defaultdict(float)
            for r in recs:
                flow[(r["source_region"], r["destination_region"])] += float(r["recommended_transfer_qty"])
            return TransfersResponse(
                provenance=self._provenance(
                    tables_queried=["offline:inventory_transfers"],
                    notice="Offline demo mode. All transfer recommendations are advisory and require human approval.",
                ),
                filters_applied=filters,
                summary={
                    "recommended_transfers": len(recs),
                    "total_recommended_units": int(sum(r["recommended_transfer_qty"] for r in recs)),
                    "pending_approval_count": sum(1 for r in recs if "pending" in r["approval_status"].lower()),
                },
                records=recs,
                flow_matrix=[
                    {"source_region": src, "destination_region": dst, "transfer_qty": int(qty)}
                    for (src, dst), qty in sorted(flow.items())
                ],
            )

        rows, cols, err = self.db.fetch_table_rows("gold", "inventory_transfers", limit=5000)
        full_name = self.db.display_table_name("gold", "inventory_transfers")
        if err:
            return TransfersResponse(
                provenance=self._provenance(missing_tables=[full_name]),
                filters_applied=filters,
                warnings=[err],
                summary={"recommended_transfers": None, "total_recommended_units": None, "pending_approval_count": None},
                records=[],
                flow_matrix=[],
            )

        mapping = resolve_schema(
            cols,
            ("medicine_id", "source_region", "destination_region", "source_warehouse", "destination_warehouse", "transfer_qty", "approval_status"),
        )
        recs = []
        flow: Dict[Tuple[str, str], float] = defaultdict(float)
        for idx, r in enumerate(rows):
            med = _to_str(pick(r, mapping, "medicine_id"))
            src = _to_str(pick(r, mapping, "source_region"))
            dst = _to_str(pick(r, mapping, "destination_region"))
            qty = _to_float(pick(r, mapping, "transfer_qty"))
            status = _to_str(pick(r, mapping, "approval_status")) or "Pending Approval"
            if medicine_id and med != medicine_id:
                continue
            if region and src != region and dst != region:
                continue
            recs.append(
                {
                    "transfer_id": _to_str(r.get("transfer_id")) or f"TRF-{idx + 1:03d}",
                    "medicine_id": med,
                    "source_region": src,
                    "source_warehouse": _to_str(pick(r, mapping, "source_warehouse")),
                    "destination_region": dst,
                    "destination_warehouse": _to_str(pick(r, mapping, "destination_warehouse")),
                    "recommended_transfer_qty": round(qty, 1) if qty is not None else None,
                    "approval_status": status,
                }
            )
            if src and dst and qty is not None:
                flow[(src, dst)] += qty

        return TransfersResponse(
            provenance=self._provenance(tables_queried=[full_name]),
            filters_applied=filters,
            summary={
                "recommended_transfers": len(recs),
                "total_recommended_units": round(sum((r["recommended_transfer_qty"] or 0.0) for r in recs), 1),
                "pending_approval_count": sum(1 for r in recs if "pending" in (r["approval_status"] or "").lower()),
            },
            records=recs,
            flow_matrix=[
                {"source_region": src, "destination_region": dst, "transfer_qty": round(qty, 1)}
                for (src, dst), qty in sorted(flow.items())
            ],
        )

    # ------------------------------------------------------------------
    # EXPIRY
    # ------------------------------------------------------------------
    def get_expiry(
        self,
        medicine_id: Optional[str] = None,
        region: Optional[str] = None,
    ) -> ExpiryResponse:
        filters = {"medicine_id": medicine_id, "region": region}
        def _bucket(days: Optional[int]) -> str:
            if days is None:
                return "Unknown"
            if days <= 30:
                return "0-30 Days"
            if days <= 60:
                return "31-60 Days"
            if days <= 90:
                return "61-90 Days"
            return "90+ Days"

        if self.mode == "demo":
            demo = self._demo()
            recs = []
            bucket_units: Dict[str, float] = defaultdict(float)
            for r in demo["expiry_records"]:
                if medicine_id and r["medicine_id"] != medicine_id:
                    continue
                if region and r["region"] != region:
                    continue
                sev = classify_expiry_severity(r["days_to_expiry"])
                enriched = {**r, "risk_level": sev, "bucket": _bucket(r["days_to_expiry"])}
                recs.append(enriched)
                bucket_units[enriched["bucket"]] += float(r["units_at_risk"])
            return ExpiryResponse(
                provenance=self._provenance(tables_queried=["offline:expiry_risk"]),
                filters_applied=filters,
                summary={
                    "batches_monitored": len(recs),
                    "total_units_at_risk": int(sum(r["units_at_risk"] for r in recs)),
                    "critical_batches_30d": sum(1 for r in recs if r["days_to_expiry"] <= 30),
                    "high_batches_60d": sum(1 for r in recs if 30 < r["days_to_expiry"] <= 60),
                },
                buckets=[{"bucket": b, "units_at_risk": int(bucket_units.get(b, 0))} for b in ("0-30 Days", "31-60 Days", "61-90 Days", "90+ Days")],
                records=sorted(recs, key=lambda x: x["days_to_expiry"]),
            )

        rows, cols, err = self.db.fetch_table_rows("gold", "expiry_risk", limit=5000)
        full_name = self.db.display_table_name("gold", "expiry_risk")
        if err:
            return ExpiryResponse(
                provenance=self._provenance(missing_tables=[full_name]),
                filters_applied=filters,
                warnings=[err],
                summary={"batches_monitored": None, "total_units_at_risk": None, "critical_batches_30d": None, "high_batches_60d": None},
                buckets=[],
                records=[],
            )

        mapping = resolve_schema(
            cols,
            ("batch_id", "medicine_id", "region", "warehouse_id", "expiry_date", "days_to_expiry", "units_at_risk", "expiry_risk_level"),
        )
        inventory_rows, inventory_cols, inventory_error = self.db.fetch_table_rows("silver", "inventory", limit=10000)
        inventory_mapping = resolve_schema(inventory_cols, ("medicine_id", "region", "batch_id", "warehouse_id", "date"))
        inventory_batches = {
            (pick(row, inventory_mapping, "medicine_id"), pick(row, inventory_mapping, "region"), pick(row, inventory_mapping, "batch_id")): row
            for row in inventory_rows
        }
        inventory_dates = [str(pick(row, inventory_mapping, "date"))[:10] for row in inventory_rows if pick(row, inventory_mapping, "date")]
        reference_date = self.db.reference_date if self.mode == "snapshot" else None
        reference_date = reference_date or (max(inventory_dates) if inventory_dates else None)
        recs = []
        bucket_units: Dict[str, float] = defaultdict(float)
        for idx, r in enumerate(rows):
            med = _to_str(pick(r, mapping, "medicine_id"))
            reg = _to_str(pick(r, mapping, "region"))
            days = _to_int(pick(r, mapping, "days_to_expiry"))
            expiry_date = (_to_str(pick(r, mapping, "expiry_date")) or "")[:10] or None
            batch_id = _to_str(pick(r, mapping, "batch_id")) or f"BAT-{idx + 1:03d}"
            inventory_batch = inventory_batches.get((med, reg, batch_id), {})
            warehouse = _to_str(pick(r, mapping, "warehouse_id")) or _to_str(pick(inventory_batch, inventory_mapping, "warehouse_id"))
            if days is None and expiry_date and reference_date:
                try:
                    days = (date.fromisoformat(expiry_date) - date.fromisoformat(reference_date)).days
                except ValueError:
                    pass
            units = _to_float(pick(r, mapping, "units_at_risk"))
            raw_sev = _to_str(pick(r, mapping, "expiry_risk_level"))
            if medicine_id and med != medicine_id:
                continue
            if region and reg != region:
                continue
            sev = classify_expiry_severity(days, raw_severity=raw_sev)
            bkt = _bucket(days)
            recs.append(
                {
                    "batch_id": batch_id,
                    "medicine_id": med,
                    "region": reg,
                    "warehouse_id": warehouse,
                    "expiry_date": expiry_date,
                    "days_to_expiry": days,
                    "units_at_risk": round(units, 1) if units is not None else None,
                    "risk_level": sev,
                    "bucket": bkt,
                }
            )
            if units is not None:
                bucket_units[bkt] += units

        return ExpiryResponse(
            provenance=self._provenance(
                tables_queried=[full_name] + ([self.db.display_table_name("silver", "inventory")] if not inventory_error else []),
                reference_date=reference_date,
            ),
            filters_applied=filters,
            summary={
                "batches_monitored": len(recs),
                "total_units_at_risk": round(sum((r["units_at_risk"] or 0.0) for r in recs), 1),
                "critical_batches_30d": sum(1 for r in recs if r["days_to_expiry"] <= 30) if all(r["days_to_expiry"] is not None for r in recs) else None,
                "high_batches_60d": sum(1 for r in recs if 30 < r["days_to_expiry"] <= 60) if all(r["days_to_expiry"] is not None for r in recs) else None,
            },
            buckets=[{"bucket": b, "units_at_risk": round(bucket_units.get(b, 0.0), 1)} for b in ("0-30 Days", "31-60 Days", "61-90 Days", "90+ Days")],
            records=sorted(recs, key=lambda x: x["days_to_expiry"] if x["days_to_expiry"] is not None else 99999),
        )

    # ------------------------------------------------------------------
    # SUPPLIERS
    # ------------------------------------------------------------------
    def get_suppliers(self, region: Optional[str] = None) -> SuppliersResponse:
        filters = {"region": region}
        if self.mode == "demo":
            demo = self._demo()
            recs = []
            for s in demo["suppliers"]:
                if region and s["base_region"] != region:
                    continue
                risk = evaluate_supplier_risk(s["lead_time_days"], s["on_time_rate_pct"], s["qualification_status"])
                recs.append({**s, **risk})
            lt_vals = [r["lead_time_days"] for r in recs if r["lead_time_days"] is not None]
            otd_vals = [r["on_time_rate_pct"] for r in recs if r["on_time_rate_pct"] is not None]
            return SuppliersResponse(
                provenance=self._provenance(
                    tables_queried=["offline:suppliers"],
                    notice="Synthetic supplier records only; qualification status does NOT represent real regulatory audit evidence.",
                ),
                filters_applied=filters,
                summary={
                    "total_suppliers": len(recs),
                    "qualified_count": sum(1 for r in recs if (r["qualification_status"] or "").lower() == "qualified"),
                    "avg_lead_time_days": round(sum(lt_vals) / len(lt_vals), 1) if lt_vals else None,
                    "avg_on_time_rate_pct": round(sum(otd_vals) / len(otd_vals), 1) if otd_vals else None,
                    "high_risk_suppliers": sum(1 for r in recs if r["risk_level"] == "High"),
                },
                risk_rules=SUPPLIER_RULES,
                records=recs,
            )

        rows, cols, err = self.db.fetch_table_rows("silver", "suppliers", limit=1000)
        full_name = self.db.display_table_name("silver", "suppliers")
        if err:
            return SuppliersResponse(
                provenance=self._provenance(missing_tables=[full_name]),
                filters_applied=filters,
                warnings=[err],
                summary={"total_suppliers": None, "qualified_count": None, "avg_lead_time_days": None, "avg_on_time_rate_pct": None, "high_risk_suppliers": None},
                risk_rules=SUPPLIER_RULES,
                records=[],
            )

        mapping = resolve_schema(cols, ("supplier_id", "supplier_name", "region", "lead_time_days", "on_time_rate", "qualification_status"))
        recs = []
        for idx, r in enumerate(rows):
            reg = _to_str(pick(r, mapping, "region"))
            if region and reg != region:
                continue
            sup_id = _to_str(pick(r, mapping, "supplier_id")) or f"SUP-{idx + 1:03d}"
            lt = _to_float(pick(r, mapping, "lead_time_days"))
            otd = normalize_rate(_to_float(pick(r, mapping, "on_time_rate")))
            qual = _to_str(pick(r, mapping, "qualification_status")) or "Not Specified"
            if qual.lower() in ("true", "false"):
                qual = "Qualified" if qual.lower() == "true" else "Unqualified"
            risk = evaluate_supplier_risk(lt, otd, qual)
            recs.append(
                {
                    "supplier_id": sup_id,
                    "supplier_label": _to_str(pick(r, mapping, "supplier_name")) or sup_id,
                    "base_region": reg,
                    "lead_time_days": round(lt, 1) if lt is not None else None,
                    "on_time_rate_pct": otd,
                    "qualification_status": qual,
                    **risk,
                }
            )
        supplier_groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for record in recs:
            supplier_groups[record["supplier_id"]].append(record)
        recs = []
        for supplier_id, entries in sorted(supplier_groups.items()):
            lead_times = [entry["lead_time_days"] for entry in entries if entry["lead_time_days"] is not None]
            on_time_rates = [entry["on_time_rate_pct"] for entry in entries if entry["on_time_rate_pct"] is not None]
            regions = sorted({entry["base_region"] for entry in entries if entry["base_region"]})
            qualifications = {entry["qualification_status"] for entry in entries}
            worst = max(entries, key=lambda entry: entry["risk_score"])
            recs.append({
                **worst,
                "base_region": ", ".join(regions) or None,
                "lead_time_days": round(sum(lead_times) / len(lead_times), 1) if lead_times else None,
                "on_time_rate_pct": round(sum(on_time_rates) / len(on_time_rates), 2) if on_time_rates else None,
                "qualification_status": next(iter(qualifications)) if len(qualifications) == 1 else "Mixed qualification",
                "risk_reasons": sorted({reason for entry in entries for reason in entry["risk_reasons"]}),
                "source_records": len(entries),
            })
        lt_vals = [r["lead_time_days"] for r in recs if r["lead_time_days"] is not None]
        otd_vals = [r["on_time_rate_pct"] for r in recs if r["on_time_rate_pct"] is not None]
        supplier_ids = {r["supplier_id"] for r in recs}
        qualified_ids = {
            supplier_id for supplier_id in supplier_ids
            if all(
                r["qualification_status"].lower() in ("qualified", "approved", "true")
                for r in recs if r["supplier_id"] == supplier_id
            )
        }
        return SuppliersResponse(
            provenance=self._provenance(
                tables_queried=[full_name],
                notice="Prototype supplier metadata only; does not constitute real regulatory qualification evidence.",
            ),
            filters_applied=filters,
            summary={
                "total_suppliers": len(supplier_ids),
                "qualified_count": len(qualified_ids) if mapping["qualification_status"] else None,
                "avg_lead_time_days": round(sum(lt_vals) / len(lt_vals), 1) if lt_vals else None,
                "avg_on_time_rate_pct": round(sum(otd_vals) / len(otd_vals), 1) if otd_vals else None,
                "high_risk_suppliers": len({r["supplier_id"] for r in recs if r["risk_level"] == "High"}),
            },
            risk_rules=SUPPLIER_RULES,
            records=recs,
        )

    # ------------------------------------------------------------------
    # MODEL MONITORING & PERFORMANCE
    # ------------------------------------------------------------------
    def get_monitoring(self) -> MonitoringResponse:
        if self.mode == "demo":
            demo = self._demo()
            series = demo["monitoring_series"]
            baseline_wape = series[0]["wape"]
            latest_wape = series[-1]["wape"]
            peak_surge_wape = max(r["wape"] for r in series if "surge" in r["scenario"].lower())
            health = evaluate_model_health(baseline_wape, latest_wape)
            surge_comp = [
                {"scenario": "Normal Demand", "mae": 4.44, "rmse": 5.88, "wape": 8.17},
                {"scenario": "Simulated Demand Surge", "mae": 8.74, "rmse": 11.17, "wape": 15.65},
            ]
            retrain_decisions = [
                {"date": r["date"], "scenario": r["scenario"], "wape": r["wape"], "decision": r["retrain_decision"]}
                for r in series
                if r["retrain_decision"] != "No Action"
            ]
            return MonitoringResponse(
                provenance=self._provenance(tables_queried=["offline:model_monitoring"]),
                summary={
                    "active_model": "pharmashield.ml.demand_forecast",
                    "active_version": "v1 (XGBoost Baseline)",
                    "health_status": health["status"],
                    "baseline_wape_pct": baseline_wape,
                    "latest_wape_pct": latest_wape,
                    "peak_surge_wape_pct": peak_surge_wape,
                    "retraining_triggers_observed": sum(1 for r in series if "trigger" in r["retrain_decision"].lower()),
                },
                monitoring_series=series,
                degradation_alerts=[health] if health["status"] != "Healthy" else [],
                surge_comparison=surge_comp,
                retraining_decisions=retrain_decisions,
            )

        rows, cols, err = self.db.fetch_table_rows("gold", "model_monitoring", limit=2000)
        full_name = self.db.display_table_name("gold", "model_monitoring")
        if err:
            return MonitoringResponse(
                provenance=self._provenance(missing_tables=[full_name]),
                warnings=[err],
                summary={
                    "active_model": "pharmashield.ml.demand_forecast",
                    "active_version": "v1 (baseline reference)",
                    "health_status": "Unavailable",
                    "baseline_wape_pct": None,
                    "latest_wape_pct": None,
                    "peak_surge_wape_pct": None,
                    "retraining_triggers_observed": None,
                },
                monitoring_series=[],
                degradation_alerts=[],
                surge_comparison=[],
                retraining_decisions=[],
            )

        mapping = resolve_schema(cols, ("date", "scenario", "model_version", "mae", "rmse", "wape", "mape", "drift_score", "retrain_decision"))
        trigger_values = {"RETRAINING_REQUESTED", "RETRAINING_TRIGGERED", "TRIGGER_RETRAINING", "RETRAIN_REQUIRED", "RETRAINING_REQUIRED", "TRUE", "YES"}
        status_column = next((column for column in cols if column.lower() == "status"), None)
        decision_values = trigger_values | {"CONTINUE_MONITORING", "NO_ACTION", "FALSE", "NO"}
        if mapping["retrain_decision"] is None and status_column and any(
            str(row.get(status_column, "")).strip().upper() in decision_values for row in rows
        ):
            mapping["retrain_decision"] = status_column
        series = []
        for r in rows:
            dt = _to_str(pick(r, mapping, "date"))
            wape_val = _to_float(pick(r, mapping, "wape"))
            if wape_val is None:
                wape_val = _to_float(pick(r, mapping, "mape"))
            series.append(
                {
                    "date": dt[:10] if dt else None,
                    "scenario": _to_str(pick(r, mapping, "scenario")) or "Standard",
                    "model_version": _to_str(pick(r, mapping, "model_version")) or "Unverified",
                    "mae": _to_float(pick(r, mapping, "mae")),
                    "rmse": _to_float(pick(r, mapping, "rmse")),
                    "wape": round(wape_val, 2) if wape_val is not None else None,
                    "drift_score": _to_float(pick(r, mapping, "drift_score")),
                    "retrain_decision": _to_str(pick(r, mapping, "retrain_decision")) or "Unavailable",
                }
            )
        series.sort(key=lambda x: x["date"] or "")
        wape_vals = [x["wape"] for x in series if x["wape"] is not None]
        baseline_wape = wape_vals[0] if wape_vals else None
        latest_wape = wape_vals[-1] if wape_vals else None
        health = evaluate_model_health(baseline_wape, latest_wape)

        by_scen: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for s in series:
            by_scen[s["scenario"]].append(s)
        surge_comp = []
        for scen, items in by_scen.items():
            maes = [i["mae"] for i in items if i["mae"] is not None]
            rmses = [i["rmse"] for i in items if i["rmse"] is not None]
            wapes = [i["wape"] for i in items if i["wape"] is not None]
            surge_comp.append(
                {
                    "scenario": scen,
                    "mae": round(sum(maes) / len(maes), 2) if maes else None,
                    "rmse": round(sum(rmses) / len(rmses), 2) if rmses else None,
                    "wape": round(sum(wapes) / len(wapes), 2) if wapes else None,
                }
            )

        workflow_evidence = self.db.workflow_evidence if self.mode == "snapshot" else {}
        governance = review_registry(self.db.registry_evidence, workflow_evidence) if self.mode == "snapshot" else {}
        return MonitoringResponse(
            provenance=self._provenance(tables_queried=[full_name]),
            warnings=[] if mapping["retrain_decision"] or workflow_evidence.get("runs") else ["Retraining decision evidence is unavailable in the monitoring table."],
            workflow_evidence=workflow_evidence,
            governance=governance,
            summary={
                "active_model": "pharmashield.ml.demand_forecast",
                "active_version": series[-1]["model_version"] if series else "Unverified",
                "health_status": health["status"],
                "baseline_wape_pct": baseline_wape,
                "latest_wape_pct": latest_wape,
                "peak_surge_wape_pct": max(wape_vals) if wape_vals else None,
                "retraining_triggers_observed": sum(
                    1 for s in series if (s["retrain_decision"] or "").strip().upper() in
                    trigger_values
                ) if mapping["retrain_decision"] else None,
            },
            monitoring_series=series,
            degradation_alerts=[health] if health["status"] in ("Watch", "Degraded") else [],
            surge_comparison=surge_comp,
            retraining_decisions=[
                {"date": s["date"], "scenario": s["scenario"], "wape": s["wape"], "decision": s["retrain_decision"]}
                for s in series if mapping["retrain_decision"]
            ],
        )

    def get_model_performance(
        self,
        medicine_id: Optional[str] = None,
        region: Optional[str] = None,
    ) -> ModelPerformanceResponse:
        filters = {"medicine_id": medicine_id, "region": region}
        model_info = {
            "registered_model": "pharmashield.ml.demand_forecast",
            "algorithm": "XGBoost",
            "baseline_version": "v1",
            "workflow": "PharmaShield_AI_Demo_Workflow",
            "governance_note": "Read-only view. No MLflow aliases or model versions are modified by this dashboard.",
        }

        if self.mode == "demo":
            demo = self._demo()
            rows = [
                r for r in demo["actual_vs_predicted"]
                if (not medicine_id or r["medicine_id"] == medicine_id)
                and (not region or r["region"] == region)
            ]
            all_pairs = [(float(r["actual_demand"]), float(r["predicted_demand"])) for r in rows]
            metrics = _compute_regression_metrics(all_pairs)
            scen_buckets: Dict[str, List[Tuple[float, float]]] = defaultdict(list)
            for r in rows:
                scen_buckets[r["scenario"]].append((float(r["actual_demand"]), float(r["predicted_demand"])))
            metrics_by_scenario = [
                {"scenario": sc, **_compute_regression_metrics(pairs), "samples": len(pairs)}
                for sc, pairs in sorted(scen_buckets.items())
            ]
            # Aggregate daily actual vs predicted for readable line chart
            by_date: Dict[str, Dict[str, float]] = defaultdict(lambda: {"actual": 0.0, "predicted": 0.0})
            date_scen: Dict[str, str] = {}
            for r in rows:
                by_date[r["date"]]["actual"] += float(r["actual_demand"])
                by_date[r["date"]]["predicted"] += float(r["predicted_demand"])
                date_scen[r["date"]] = r["scenario"]
            series = [
                {
                    "date": d,
                    "actual": round(v["actual"], 1),
                    "predicted": round(v["predicted"], 1),
                    "scenario": date_scen[d],
                }
                for d, v in sorted(by_date.items())
            ]
            return ModelPerformanceResponse(
                provenance=self._provenance(tables_queried=["offline:model_predictions", "offline:forecasting_features"]),
                filters_applied=filters,
                model_info=model_info,
                metrics=metrics,
                metrics_by_scenario=metrics_by_scenario,
                actual_vs_predicted=series,
                feature_count=18,
            )

        rows, cols, err = self.db.fetch_table_rows("gold", "model_predictions", limit=10000)
        full_name = self.db.display_table_name("gold", "model_predictions")
        feat_cols = self.db.inspect_table_columns("gold", "forecasting_features")
        feature_labels = resolve_schema(feat_cols or [], ("date", "demand", "predicted_demand"))
        feature_count = sum(column not in feature_labels.values() for column in feat_cols) if feat_cols else None
        if err:
            return ModelPerformanceResponse(
                provenance=self._provenance(missing_tables=[full_name]),
                filters_applied=filters,
                warnings=[err],
                model_info=model_info,
                metrics={"mae": None, "rmse": None, "wape": None},
                metrics_by_scenario=[],
                actual_vs_predicted=[],
                feature_count=feature_count,
            )

        mapping = resolve_schema(cols, ("date", "medicine_id", "region", "actual_demand", "predicted_demand", "scenario"))
        all_pairs: List[Tuple[float, float]] = []
        scen_buckets: Dict[str, List[Tuple[float, float]]] = defaultdict(list)
        by_date: Dict[str, Dict[str, float]] = defaultdict(lambda: {"actual": 0.0, "predicted": 0.0})
        for r in rows:
            med = _to_str(pick(r, mapping, "medicine_id"))
            reg = _to_str(pick(r, mapping, "region"))
            dt = _to_str(pick(r, mapping, "date"))
            act = _to_float(pick(r, mapping, "actual_demand"))
            pred = _to_float(pick(r, mapping, "predicted_demand"))
            scen = _to_str(pick(r, mapping, "scenario")) or "Standard"
            if medicine_id and med != medicine_id:
                continue
            if region and reg != region:
                continue
            if act is not None and pred is not None:
                all_pairs.append((act, pred))
                scen_buckets[scen].append((act, pred))
                if dt:
                    d_key = dt[:10]
                    by_date[d_key]["actual"] += act
                    by_date[d_key]["predicted"] += pred

        return ModelPerformanceResponse(
            provenance=self._provenance(tables_queried=[full_name]),
            filters_applied=filters,
            model_info=model_info,
            metrics=_compute_regression_metrics(all_pairs),
            metrics_by_scenario=[
                {"scenario": sc, **_compute_regression_metrics(pairs), "samples": len(pairs)}
                for sc, pairs in sorted(scen_buckets.items())
            ],
            actual_vs_predicted=[
                {"date": d, "actual": round(v["actual"], 1), "predicted": round(v["predicted"], 1)}
                for d, v in sorted(by_date.items())
            ],
            feature_count=feature_count,
        )

    # ------------------------------------------------------------------
    # DATA QUALITY / DATAOPS
    # ------------------------------------------------------------------
    def get_data_quality(self) -> DataQualityResponse:
        if self.mode == "demo":
            demo = self._demo()
            dq = demo["data_quality"]
            bronze = dq["bronze_rows"]
            silver = dq["silver_rows"]
            quarantine = dq["quarantine_rows"]
            pass_rate = round((silver / bronze) * 100.0, 2) if bronze > 0 else None
            tables = [
                TableStatus(table=f"pharmashield.{s}.{t}", exists=True, row_count={
                    ("bronze", "sales"): bronze,
                    ("silver", "sales"): silver,
                    ("quarantine", "sales"): quarantine,
                    ("silver", "inventory"): len(demo["inventory"]),
                    ("silver", "suppliers"): len(demo["suppliers"]),
                    ("gold", "inventory_summary"): len(demo["inventory"]),
                    ("gold", "forecasting_features"): silver,
                    ("gold", "model_predictions"): len(demo["actual_vs_predicted"]),
                    ("gold", "demand_forecasts"): len(demo["forecasts"]),
                    ("gold", "shortage_risk"): len(demo["shortage_records"]),
                    ("gold", "inventory_transfers"): len(demo["transfers"]),
                    ("gold", "expiry_risk"): len(demo["expiry_records"]),
                    ("gold", "model_monitoring"): len(demo["monitoring_series"]),
                    ("gold", "rollback_events"): len(demo["rollback_events"]),
                }.get((s, t), 0))
                for s, t in EXPECTED_TABLES
            ]
            layers = [
                {"layer": "Bronze", "description": "Raw synthetic sales ingestion", "records": bronze, "status": "Healthy"},
                {"layer": "Quarantine", "description": "Validation failures isolated from analytics", "records": quarantine, "status": "Monitored"},
                {"layer": "Silver", "description": "Cleaned, validated, deduplicated core tables", "records": silver, "status": "Healthy"},
                {"layer": "Gold", "description": "Business aggregates, ML features, forecasts & risk outputs", "records": len(demo["forecasts"]) + len(demo["inventory"]) + len(demo["shortage_records"]), "status": "Healthy"},
            ]
            return DataQualityResponse(
                provenance=self._provenance(tables_queried=["offline:medallion_counts"]),
                summary={
                    "bronze_records": bronze,
                    "silver_valid_records": silver,
                    "quarantined_records": quarantine,
                    "validation_pass_rate_pct": pass_rate,
                    "tables_healthy": len(tables),
                    "tables_expected": len(EXPECTED_TABLES),
                },
                layers=layers,
                tables=tables,
                quarantine_reasons=dq["quarantine_reasons"],
            )

        statuses: List[TableStatus] = []
        counts: Dict[Tuple[str, str], Optional[int]] = {}
        queried: List[str] = []
        missing: List[str] = []
        for schema, tbl in EXPECTED_TABLES:
            cols = self.db.inspect_table_columns(schema, tbl)
            full_name = self.db.display_table_name(schema, tbl)
            if cols is None:
                statuses.append(TableStatus(table=full_name, exists=False, error="Unavailable or inaccessible"))
                missing.append(full_name)
                counts[(schema, tbl)] = None
            else:
                cnt, err = self.db.fetch_table_count(schema, tbl)
                statuses.append(TableStatus(table=full_name, exists=True, row_count=cnt, columns=cols, error=err))
                queried.append(full_name)
                counts[(schema, tbl)] = cnt

        bronze = counts.get(("bronze", "sales"))
        silver = counts.get(("silver", "sales"))
        quarantine = counts.get(("quarantine", "sales"))
        pass_rate = round((silver / bronze) * 100.0, 2) if (bronze and bronze > 0 and silver is not None) else None

        # Quarantine breakdown if table has reason column
        q_reasons: List[Dict[str, Any]] = []
        q_rows, q_cols, q_err = self.db.fetch_table_rows("quarantine", "sales", limit=2000)
        if not q_err and q_rows:
            q_map = resolve_schema(q_cols, ("quarantine_reason",))
            if q_map.get("quarantine_reason"):
                c = Counter(_to_str(pick(r, q_map, "quarantine_reason")) or "Unspecified" for r in q_rows)
                q_reasons = [{"reason": k, "count": v} for k, v in c.most_common(10)]

        gold_sum = sum(v for (s, _), v in counts.items() if s == "gold" and v is not None)
        has_gold = any(v is not None for (s, _), v in counts.items() if s == "gold")
        layers = [
            {"layer": "Bronze", "description": "Raw ingestion Delta table", "records": bronze, "status": "Healthy" if bronze is not None else "Unavailable"},
            {"layer": "Quarantine", "description": "Isolated validation failures", "records": quarantine, "status": "Monitored" if quarantine is not None else "Unavailable"},
            {"layer": "Silver", "description": "Validated core Delta tables", "records": silver, "status": "Healthy" if silver is not None else "Unavailable"},
            {"layer": "Gold", "description": "Curated analytics & MLOps tables", "records": gold_sum if has_gold else None, "status": "Healthy" if has_gold else "Unavailable"},
        ]
        return DataQualityResponse(
            provenance=self._provenance(tables_queried=queried, missing_tables=missing),
            summary={
                "bronze_records": bronze,
                "silver_valid_records": silver,
                "quarantined_records": quarantine,
                "validation_pass_rate_pct": pass_rate,
                "tables_healthy": sum(1 for t in statuses if t.exists and not t.error),
                "tables_expected": len(EXPECTED_TABLES),
            },
            layers=layers,
            tables=statuses,
            quarantine_reasons=q_reasons,
        )

    # ------------------------------------------------------------------
    # ROLLBACK
    # ------------------------------------------------------------------
    def get_rollback(self) -> RollbackResponse:
        verification_note = "Historical rollback verification requires event-linked execution and alias readback. Current alias state is reported separately."
        if self.mode == "demo":
            demo = self._demo()
            events = demo["rollback_events"]
            return RollbackResponse(
                provenance=self._provenance(tables_queried=["offline:rollback_events"]),
                verification_note=verification_note,
                summary={
                    "total_rollback_events": len(events),
                    "verified_events": sum(1 for e in events if e.get("verified") is True),
                    "unverified_events": sum(1 for e in events if e.get("verified") is not True),
                    "current_baseline_version": "v1 (XGBoost Baseline)",
                },
                events=events,
            )

        rows, cols, err = self.db.fetch_table_rows("gold", "rollback_events", limit=1000)
        full_name = self.db.display_table_name("gold", "rollback_events")
        if err:
            return RollbackResponse(
                provenance=self._provenance(missing_tables=[full_name]),
                warnings=[err],
                verification_note=verification_note,
                summary={
                    "total_rollback_events": None,
                    "verified_events": None,
                    "unverified_events": None,
                    "current_baseline_version": "v1 (XGBoost Baseline)",
                },
                events=[],
            )

        mapping = resolve_schema(cols, ("date", "rollback_from", "rollback_to", "rollback_reason", "rollback_status"))
        registry = self.db.registry_evidence if self.mode == "snapshot" else {}
        aliases = {str(row.get("alias_name", "")).lower(): str(row.get("version_num")) for row in registry.get("aliases", [])}
        events = []
        for idx, r in enumerate(rows):
            raw_status = pick(r, mapping, "rollback_status")
            status_str = _to_str(raw_status) or "Unverified"
            historical = next((item for item in (self.db.rollback_evidence if self.mode == "snapshot" else [])
                               if item.get("source") == "databricks_workspace_saved_notebook_outputs"
                               and item.get("event_time") == _to_str(pick(r, mapping, "date"))
                               and item.get("from_version") == _to_str(pick(r, mapping, "rollback_from"))
                               and item.get("to_version") == _to_str(pick(r, mapping, "rollback_to"))
                               and item.get("model_alias") == r.get("model_alias")
                               and item.get("reason") == _to_str(pick(r, mapping, "rollback_reason"))
                               and item.get("historical_execution_verified") is True
                               and status_str.strip().upper() == "SUCCESS"
                               and item.get("restored_version_readback") == _to_str(pick(r, mapping, "rollback_to"))), None)
            is_verified = bool(historical) or (r.get("execution_verified") is True and r.get("model_state_verified") is True)
            events.append(
                {
                    "event_id": _to_str(r.get("event_id")) or f"RBK-{idx + 1:03d}",
                    "timestamp": _to_str(pick(r, mapping, "date")),
                    "from_version": _to_str(pick(r, mapping, "rollback_from")),
                    "to_version": _to_str(pick(r, mapping, "rollback_to")),
                    "trigger_reason": _to_str(pick(r, mapping, "rollback_reason")),
                    "verification_status": "Verified historical notebook execution" if historical else "Verified" if is_verified else f"Unverified (source reported {status_str})",
                    "verified": is_verified,
                    "model_alias": _to_str(r.get("model_alias")),
                    "current_alias_version": aliases.get(str(r.get("model_alias", "")).lower()),
                    "registry_checked_at": registry.get("captured_at"),
                    "execution_finished_at": historical.get("execution_finished_at") if historical else None,
                    "evidence_notebook": historical.get("notebook_path") if historical else None,
                    "note": "Saved notebook output confirms the restored alias version; execution and audit timestamps match this historical event. The current alias reflects a later observation." if historical else "Current alias state is a separate observation. Historical rollback execution requires event-linked evidence." if registry else None,
                }
            )
        return RollbackResponse(
            provenance=self._provenance(tables_queried=[full_name]),
            verification_note=verification_note,
            summary={
                "total_rollback_events": len(events),
                "verified_events": sum(1 for e in events if e["verified"]),
                "unverified_events": sum(1 for e in events if not e["verified"]),
                "current_baseline_version": "v1 (XGBoost Baseline)",
            },
            events=events,
        )

    # ------------------------------------------------------------------
    # EXECUTIVE OVERVIEW
    # ------------------------------------------------------------------
    def get_overview(
        self,
        medicine_id: Optional[str] = None,
        region: Optional[str] = None,
    ) -> OverviewResponse:
        filters = {"medicine_id": medicine_id, "region": region}
        inv = self.get_inventory(medicine_id=medicine_id, region=region)
        sht = self.get_shortages(medicine_id=medicine_id, region=region)
        exp = self.get_expiry(medicine_id=medicine_id, region=region)
        fcst = self.get_forecasts(medicine_id=medicine_id, region=region)
        mon = self.get_monitoring()
        sup = self.get_suppliers(region=region)

        # Combine regional risk snapshot
        reg_inv = {r["region"]: r["available_stock"] for r in inv.by_region}
        reg_sht = {r["region"]: r["shortage_qty"] for r in sht.by_region}
        reg_exp: Dict[str, float] = defaultdict(float)
        for r in exp.records:
            if r.get("region") and r.get("units_at_risk") is not None:
                reg_exp[r["region"]] += float(r["units_at_risk"])
        all_regs = sorted(set(reg_inv.keys()) | set(reg_sht.keys()) | set(reg_exp.keys()))
        regional_risk = [
            {
                "region": rg,
                "available_stock": round(reg_inv.get(rg, 0.0), 1) if rg in reg_inv else None,
                "shortage_qty": round(reg_sht.get(rg, 0.0), 1) if sht.summary.get("unique_sku_region_alerts") is not None else None,
                "expiry_units_at_risk": round(reg_exp.get(rg, 0.0), 1) if exp.summary.get("total_units_at_risk") is not None else None,
            }
            for rg in all_regs
        ]

        # Unified demand snapshot: last 14 historical days + 7 forecast days
        demand_snapshot = [
            {"date": x["date"], "actual": x["actual_demand"], "predicted": None}
            for x in fcst.historical[-14:]
        ] + [
            {"date": x["forecast_date"], "actual": None, "predicted": x["predicted_demand"]}
            for x in fcst.forecasts
        ]

        # Advisory alerts synthesis
        alerts: List[Dict[str, Any]] = []
        if (sht.summary.get("critical_alerts") or 0) > 0:
            alerts.append(
                {
                    "type": "Shortage Risk",
                    "severity": "Critical",
                    "message": f"{sht.summary['critical_alerts']} critical SKU-region shortage alert(s) projected in forecast horizon.",
                    "action": "Review Shortage Intelligence & advisory redistribution plan.",
                }
            )
        if (exp.summary.get("critical_batches_30d") or 0) > 0:
            alerts.append(
                {
                    "type": "Expiry Risk",
                    "severity": "High",
                    "message": f"{exp.summary['critical_batches_30d']} batch(es) expiring within 30 days of simulation reference date.",
                    "action": "Inspect Expiry Intelligence for FEFO dispatch review.",
                }
            )
        if (fcst.summary.get("surge_alerts_count") or 0) > 0:
            alerts.append(
                {
                    "type": "Demand Surge",
                    "severity": "Medium",
                    "message": f"{fcst.summary['surge_alerts_count']} SKU-region pair(s) exceed +25% vs historical baseline.",
                    "action": "Verify surge assumptions in Demand Forecasting & MLOps.",
                }
            )
        if (sup.summary.get("high_risk_suppliers") or 0) > 0:
            alerts.append(
                {
                    "type": "Supplier Risk",
                    "severity": "Medium",
                    "message": f"{sup.summary['high_risk_suppliers']} supplier(s) flagged High risk by transparent rule thresholds.",
                    "action": "Review Supplier Intelligence lead-time and OTD metrics.",
                }
            )

        queried = sorted(set(inv.provenance.tables_queried + sht.provenance.tables_queried + exp.provenance.tables_queried + fcst.provenance.tables_queried + mon.provenance.tables_queried))
        missing = sorted(set(inv.provenance.missing_tables + sht.provenance.missing_tables + exp.provenance.missing_tables + fcst.provenance.missing_tables + mon.provenance.missing_tables))

        return OverviewResponse(
            provenance=self._provenance(
                tables_queried=queried,
                missing_tables=missing,
                reference_date=fcst.provenance.reference_date,
                forecast_horizon_label=fcst.provenance.forecast_horizon_label,
            ),
            filters_applied=filters,
            warnings=list(dict.fromkeys(inv.warnings + sht.warnings + exp.warnings + fcst.warnings + mon.warnings)),
            kpis={
                "total_medicines": inv.summary.get("unique_medicines"),
                "total_available_inventory": inv.summary.get("total_available_stock"),
                "shortage_alerts": sht.summary.get("unique_sku_region_alerts"),
                "peak_shortage_units": sht.summary.get("total_peak_shortage_units"),
                "expiry_units_at_risk": exp.summary.get("total_units_at_risk"),
                "critical_expiry_batches": exp.summary.get("critical_batches_30d"),
                "model_health_status": mon.summary.get("health_status"),
                "latest_wape_pct": mon.summary.get("latest_wape_pct"),
            },
            regional_risk=regional_risk,
            risk_breakdown=sht.by_severity,
            demand_snapshot=demand_snapshot,
            model_health=mon.summary,
            advisory_alerts=alerts,
        )

    # ------------------------------------------------------------------
    # SYSTEM ARCHITECTURE METADATA
    # ------------------------------------------------------------------
    def get_architecture(self) -> ArchitectureResponse:
        return ArchitectureResponse(
            provenance=self._provenance(tables_queried=["metadata:existing_workspace"]),
            workspace={
                "name": "WorkspaceAjay",
                "hostname": "adb-7405608494492851.11.azuredatabricks.net",
                "catalog": self.settings.databricks_catalog,
                "lakeflow_job": "PharmaShield_AI_Demo_Workflow",
                "registered_model": "pharmashield.ml.demand_forecast",
                "baseline_algorithm": "XGBoost (Version 1)",
                "prototype_scale": "20 SKUs • 3 Regions • 6 Warehouses • 5 Suppliers • 365d History • 7d Forecast",
            },
            notebooks=EXISTING_NOTEBOOKS,
            tables=[
                {"schema": s, "table": t, "full_name": f"{self.settings.databricks_catalog}.{s}.{t}"}
                for s, t in EXPECTED_TABLES
            ],
            layers=[
                {"name": "Bronze", "purpose": "Raw ingested sales data", "objects": ["pharmashield.bronze.sales"]},
                {"name": "Quarantine", "purpose": "Invalid records isolated by data quality rules", "objects": ["pharmashield.quarantine.sales"]},
                {"name": "Silver", "purpose": "Cleaned, validated core entity & transaction tables", "objects": ["pharmashield.silver.sales", "pharmashield.silver.inventory", "pharmashield.silver.suppliers"]},
                {"name": "Gold", "purpose": "Curated features, forecasts, shortage/expiry/transfer risk & MLOps tables", "objects": [f"pharmashield.gold.{t}" for s, t in EXPECTED_TABLES if s == "gold"]},
                {"name": "MLflow Registry", "purpose": "Versioned forecasting model registry", "objects": ["pharmashield.ml.demand_forecast (v1 baseline)"]},
                {"name": "FastAPI Layer", "purpose": "Read-only SQL connector, TTL cache, validation, rule-based risk engine", "objects": ["12 REST endpoints + Swagger /docs"]},
                {"name": "React Control Center", "purpose": "Advisory pharmaceutical intelligence UI with ECharts", "objects": ["10 interactive pages (light/dark mode)"]},
            ],
            phases=PROJECT_PHASES,
        )
