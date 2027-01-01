"""Read-only disease-history and precomputed research forecasts; no runtime training."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from pathlib import Path

from app.services.disease_features import REGIONS, signature, asof_events

DATA_DIRECTORY = Path(__file__).resolve().parents[1] / "data"
REQUESTED_DISEASES = ["Chickenpox", "Dengue", "Tuberculosis", "Avian influenza", "Seasonal influenza", "Heat-related illness"]


class DiseaseDemandService:
    def __init__(self, data_service, data_directory=None):
        self.data = data_service
        directory = Path(data_directory or DATA_DIRECTORY)
        self.errors = []
        def load(name):
            try:
                payload = json.loads((directory/name).read_text())
                if payload.get("format_version") != 1: raise ValueError("version")
                return payload
            except (OSError, ValueError, AttributeError):
                self.errors.append(f"{name} is unavailable; run the documented local import/training workflow.")
                return {}
        self.outbreak = load("idsp_outbreaks.json")
        self.catalogue = load("disease_medicines.json")
        self.model = load("disease_model.json")
        self.valid_model = bool(self.model)
        if self.valid_model:
            self.valid_model = self.model.get("outbreak_signature") == signature(self.outbreak) and self.model.get("catalogue_signature") == signature(self.catalogue)
            if self.data.mode != "snapshot":
                self.valid_model = False
            else:
                table = self.data.db.tables.get(self.data.settings.databricks_catalog+".silver.sales", {})
                self.valid_model = self.valid_model and self.model.get("source_sales_signature") == signature(table.get("rows", []))
            if not self.valid_model:
                self.errors.append("Research forecasts are unavailable: source signatures or active data mode differ from the trained experiment. Retrain locally after reviewing the sources.")

    def response(self, region="Mumbai", disease=None, medicine=None):
        observations = self.outbreak.get("observations", [])
        observed_diseases = sorted({r["disease"] for r in observations})
        diseases = sorted(set(observed_diseases + REQUESTED_DISEASES))
        disease = disease or (observed_diseases[0] if observed_diseases else "Acute diarrhoeal disease")
        medicines = self.catalogue.get("medicines", [])
        medicine = medicine or (medicines[0]["medicine_id"] if medicines else None)
        selected = [r for r in observations if r["region"] == region and r["disease"] == disease]
        latest = {}
        for row in sorted(selected, key=lambda r: (r["report_week_end"], r["assumed_available_at"])):
            latest[row["event_id"]] = row
        reference = self.model.get("reference_date")
        known_asof = asof_events(selected, reference) if reference else []
        status = "experimental" if self.valid_model and selected else "insufficient_data"
        regional_metrics = None
        metric = next((r for r in self.model.get("metrics", []) if r["disease"] == disease), None)
        if metric:
            regional_metrics = next((r for r in metric.get("by_region", []) if r["region"] == region), None)
        if self.valid_model and selected and not known_asof:
            status = "not_available_at_forecast_origin"
        forecasts = []
        if self.valid_model and selected and known_asof:
            forecasts = [r for r in self.model.get("forecasts", []) if r["region"] == region and r["disease"] == disease and r["medicine_id"] == medicine]
        reports = self.outbreak.get("reports", [])
        checked_weeks = {r["week"] for r in reports if r.get("status") == "parsed" and r.get("week")}
        # Counts concern extracted documents, not comprehensive district surveillance.
        history = []
        first_seen = {}
        for row in sorted(selected, key=lambda r: r["report_week_end"]):
            first_seen.setdefault(row["event_id"], row)
        for week in range(1, 53):
            matches = [r for r in first_seen.values() if r["report_week"] == week]
            history.append({"week": week, "week_end": date.fromisocalendar(self.outbreak.get("year", 2025), week, 7).isoformat(),
                            "reported_event_cases": sum(r["reported_cases"] for r in matches) if matches else None,
                            "reported_events": len(matches), "report_reviewed": week in checked_weeks,
                            "coverage": "matched_official_event" if matches else "no_matching_record" if week in checked_weeks else "report_not_in_extraction"})
        names = {r["medicine_id"]: r["generic_name"] for r in medicines}
        return {
            "status": status, "region": region, "disease": disease, "medicine": medicine,
            "regions": list(REGIONS), "diseases": diseases, "medicines": medicines,
            "available_diseases_by_region": {r: sorted({row["disease"] for row in observations if row["region"] == r}) for r in REGIONS},
            "provenance": {"outbreak_origin": "official_idsp", "outbreak_year": self.outbreak.get("year"), "sales_origin": "synthetic", "medicine_names_origin": "official_nlem_2022", "sku_assignment_origin": "synthetic",
                           "retrieved_at": self.outbreak.get("retrieved_at"), "reference_date": reference, "trained_at": self.model.get("trained_at"),
                           "geography": self.outbreak.get("geography", {}).get(region), "availability_policy": self.outbreak.get("availability_policy"),
                           "sales_source_note": "No verified city × SKU × daily company-sales source was found in the checked public sources. Existing generated project sales are reused in an isolated experiment; DEMO SKU names are illustrative assignments."},
            "summary": {"reports_downloaded": len(reports), "report_weeks_reviewed": len(checked_weeks), "expected_weeks": 52,
                        "official_events_all_regions": len({r["event_id"] for r in observations}), "selected_events": len(latest),
                        "selected_reported_cases": sum(r["reported_cases"] for r in latest.values()) if latest else None,
                        "events_known_at_origin": len(known_asof), "synthetic_training_rows": self.model.get("rows"), "production_ready": False},
            "history": history, "events": sorted(latest.values(), key=lambda r: r["onset_date"], reverse=True),
            "forecasts": [{**r, "generic_name": names.get(r["medicine_id"])} for r in forecasts],
            "model_comparison": {"metrics_scope": "All demo medicine SKUs in selected region; not the selected single SKU", "selected_region": regional_metrics,
                                 "all_regions": metric, "evaluation": self.model.get("evaluation"),
                                 "base_features": self.model.get("base_features", []), "outbreak_features": self.model.get("outbreak_features", []),
                                 "hyperparameters": self.model.get("hyperparameters"), "model_family": "XGBoost regression", "model_sources_match": self.valid_model},
            "sources": [{"label": "IDSP weekly reports", "url": self.outbreak.get("source_index", "https://idsp.mohfw.gov.in/")},
                        {"label": "CDSCO NLEM 2022 medicine names", "url": "https://cdsco.gov.in/opencms/resources/UploadCDSCOWeb/2018/UploadConsumer/nlem2022.pdf"}],
            "warnings": self.errors + self.model.get("limitations", []) + ["This page does not predict new disease cases or recommend medicines, regimens or doses. No procurement, transfers or model promotions are executed.",
                         "Forecast dates follow the historical experiment reference date, not today's date. No new outbreaks after the forecast origin are assumed."]}
