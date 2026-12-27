from copy import deepcopy
from datetime import date, timedelta

import pytest

from app.services.governance import review_registry
from app.services.prototype_analytics import build_inventory_plan, estimate_error_bands


def predictions():
    return [{"medicine_id": medicine, "region": "Mumbai", "date": (date(2025, 1, 1) + timedelta(days=day)).isoformat(),
             "actual": 100 + (day % 3), "predicted": 100}
            for medicine in ("A", "B") for day in range(40)]


def forecasts():
    return [{"medicine_id": medicine, "region": "Mumbai", "forecast_date": f"2026-01-{day:02d}", "predicted_demand": 100}
            for medicine in ("A", "B") for day in range(1, 8)]


def test_error_bands_calibrate_displayed_aggregate_and_do_not_change_source():
    source, future = predictions(), forecasts()
    original = deepcopy((source, future))
    result = estimate_error_bands(source, future)
    assert result["status"] == "available"
    assert result["calibration_end"] < result["evaluation_start"]
    assert result["radius_units"] == 4  # Error is aggregated across A and B at each date.
    assert result["historical_coverage_pct"] == 100
    assert result["bands"]["2026-01-01"] == {"estimated_lower_bound": 196, "estimated_upper_bound": 204}
    assert (source, future) == original
    assert "recursive" in result["note"]


def test_error_band_evaluation_labels_do_not_leak_into_calibration():
    source = predictions()
    baseline = estimate_error_bands(source, forecasts())
    for row in source:
        if row["date"] > baseline["calibration_end"]:
            row["actual"] += 1000
    changed = estimate_error_bands(source, forecasts())
    assert changed["radius_units"] == baseline["radius_units"]
    assert changed["bands"] == baseline["bands"]
    assert changed["historical_coverage_pct"] == 0


@pytest.mark.parametrize("problem", ["missing_history", "duplicate_history", "nonfinite_history", "duplicate_forecast", "partial_forecast"])
def test_error_bands_reject_incomplete_or_ambiguous_inputs(problem):
    source, future = predictions(), forecasts()
    if problem == "missing_history":
        source.pop()
    elif problem == "duplicate_history":
        source.append(dict(source[0]))
    elif problem == "nonfinite_history":
        source[0]["actual"] = float("nan")
    elif problem == "duplicate_forecast":
        future.append(dict(future[0]))
    else:
        future.pop()
    assert estimate_error_bands(source, future)["status"] == "insufficient_data"


def inventory():
    return [
        {"medicine_id": "A", "region": "Mumbai", "warehouse_id": "WH1", "available_stock": 0},
        {"medicine_id": "A", "region": "Mumbai", "warehouse_id": "WH2", "available_stock": 500},
    ]


def suppliers():
    return [
        {"medicine_id": "A", "supplier_id": "FAST", "qualified": True, "lead_time_days": 1, "on_time_delivery_rate": .80},
        {"medicine_id": "A", "supplier_id": "RELIABLE", "qualified": True, "lead_time_days": 3, "on_time_delivery_rate": .99},
        {"medicine_id": "A", "supplier_id": "UNQUALIFIED", "qualified": False, "lead_time_days": 1, "on_time_delivery_rate": 1},
    ]


def test_planning_conserves_demand_includes_empty_stock_and_preserves_unknown_reservations():
    source = inventory()
    plan = build_inventory_plan(source, forecasts(), suppliers(), "2025-12-31")
    positions = plan["positions"]
    assert len(positions) == 2
    assert sum(row["estimated_daily_demand"] for row in positions) == 100
    assert positions[0]["estimated_daily_demand"] == positions[1]["estimated_daily_demand"] == 50
    assert positions[0]["estimated_gross_days_of_cover"] == 0
    assert positions[1]["estimated_gross_days_of_cover"] == 10
    assert positions[0]["suggested_safety_stock"] == 50
    assert positions[0]["suggested_reorder_point"] == 200
    assert positions[0]["candidate_supplier"]["supplier_id"] == "RELIABLE"
    assert plan["reorder_candidates"] == 1
    assert "reserved_stock" not in source[0]
    assert "Unknown reservations" in " ".join(plan["assumptions"])


def test_planning_combines_batches_without_assigning_multiple_demand_shares():
    source = inventory()
    source.append({**source[1], "available_stock": 100})
    positions = build_inventory_plan(source, forecasts(), suppliers(), "2025-12-31")["positions"]
    assert len(positions) == 2
    assert positions[1]["gross_stock"] == 600
    assert positions[1]["estimated_daily_demand"] == 50


def test_planning_zero_demand_has_no_infinite_cover():
    future = forecasts()
    for row in future:
        row["predicted_demand"] = 0
    position = build_inventory_plan(inventory(), future, [], "2025-12-31")["positions"][0]
    assert position["estimated_gross_days_of_cover"] is None
    assert position["status"] == "No forecast demand"
    assert position["candidate_supplier"] is None


@pytest.mark.parametrize("problem", ["partial", "duplicate", "wrong_dates", "wrong_stock_date"])
def test_planning_requires_complete_matching_forecast_and_inventory_dates(problem):
    future, stock = [row for row in forecasts() if row["medicine_id"] == "A"], inventory()
    if problem == "partial":
        future.pop()
    elif problem == "duplicate":
        future.append(dict(future[0]))
    elif problem == "wrong_dates":
        future[0]["forecast_date"] = "2025-12-31"
    else:
        for row in stock:
            row["snapshot_date"] = "2025-12-30"
    assert build_inventory_plan(stock, future, suppliers(), "2025-12-31")["positions"] == []


def registry():
    return {
        "model_name": "pharmashield.ml.demand_forecast", "captured_at": "2026-12-27T00:00:00Z",
        "aliases": [{"alias_name": "demochampion", "version_num": 3}, {"alias_name": "demoprevious", "version_num": 1}],
        "versions": [{"version": 3, "run_id": "training", "status": "READY"}],
        "training_runs": [{"version": "3", "run_id": "training", "status": "FINISHED",
                           "metrics": {"champion_WAPE": 20, "challenger_WAPE": 10, "improvement_percent": 50},
                           "tags": {"validation_status": "PASSED", "mlflow.databricks.jobID": "10", "mlflow.databricks.jobRunID": "20"}}],
    }


def workflow():
    return {"job_id": 10, "runs": [{"state": {"result_state": "SUCCESS"}, "tasks": [
        {"task_key": "retrain_model", "run_id": 20, "state": {"result_state": "SUCCESS"}},
    ]}]}


def test_promotion_requires_matched_registry_run_metrics_and_successful_workflow():
    result = review_registry(registry(), workflow())
    assert result["promotion_verified"] is True
    assert result["champion_version"] == "3"
    assert result["validation"]["workflow_execution_verified"] is True
    assert result["validation"]["improvement_pct"] == 50


@pytest.mark.parametrize("problem", ["failed_gate", "wrong_run", "wrong_job", "failed_task", "failed_parent", "unfinished_run", "wrong_model", "missing_capture"])
def test_promotion_fails_closed_for_incomplete_or_contradictory_evidence(problem):
    source, jobs = registry(), workflow()
    if problem == "failed_gate":
        source["training_runs"][0]["metrics"]["challenger_WAPE"] = 15
    elif problem == "wrong_run":
        jobs["runs"][0]["tasks"][0]["run_id"] = 999
    elif problem == "wrong_job":
        jobs["job_id"] = 999
    elif problem == "failed_task":
        jobs["runs"][0]["tasks"][0]["state"]["result_state"] = "FAILED"
    elif problem == "failed_parent":
        jobs["runs"][0]["state"]["result_state"] = "FAILED"
    elif problem == "unfinished_run":
        source["training_runs"][0]["status"] = "RUNNING"
    elif problem == "wrong_model":
        source["model_name"] = "another.ml.model"
    else:
        source.pop("captured_at")
    assert review_registry(source, jobs)["promotion_verified"] is False
