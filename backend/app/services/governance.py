"""Interpret captured registry and workflow evidence without cloud mutations."""
from __future__ import annotations

from typing import Any, Dict

from app.services.prototype_analytics import finite_number


def review_registry(registry: Dict[str, Any], workflow: Dict[str, Any]) -> Dict[str, Any]:
    aliases = {str(row.get("alias_name", "")).lower(): str(row.get("version_num")) for row in registry.get("aliases", [])}
    champion = aliases.get("demochampion")
    result: Dict[str, Any] = {
        "captured_at": registry.get("captured_at"), "model_name": registry.get("model_name"),
        "champion_alias": "DemoChampion", "champion_version": champion,
        "previous_version": aliases.get("demoprevious"), "promotion_verified": False,
        "forecast_baseline_version": "1", "validation": None,
        "note": "Registry evidence is unavailable." if not champion else "The captured alias identifies the demo champion. Existing forecast and monitoring tables remain baseline outputs.",
    }
    version = next((row for row in registry.get("versions", []) if str(row.get("version")) == champion), None)
    if not version:
        return result
    run = next((row for row in registry.get("training_runs", []) if row.get("run_id") == version.get("run_id")), None)
    if not run:
        return result
    metrics = run.get("metrics", {})
    challenger, baseline = finite_number(metrics.get("challenger_WAPE")), finite_number(metrics.get("champion_WAPE"))
    improvement = ((baseline - challenger) / baseline * 100) if baseline is not None and baseline > 0 and challenger is not None else None
    passed = challenger is not None and 0 <= challenger <= 12 and improvement is not None and improvement >= 5
    job_id = str(run.get("tags", {}).get("mlflow.databricks.jobID") or "")
    task_run_id = str(run.get("tags", {}).get("mlflow.databricks.jobRunID") or "")
    matching_task = any(
        task_run_id and str(task.get("run_id")) == task_run_id and task.get("task_key") == "retrain_model"
        and task.get("state", {}).get("result_state") == "SUCCESS"
        and str(workflow.get("job_id") or "") == job_id
        and item.get("state", {}).get("result_state") == "SUCCESS"
        for item in workflow.get("runs", []) for task in item.get("tasks", [])
    )
    result["validation"] = {
        "run_id": run.get("run_id"), "scenario": run.get("params", {}).get("scenario"),
        "champion_wape_pct": baseline, "challenger_wape_pct": challenger,
        "improvement_pct": round(improvement, 2) if improvement is not None else None,
        "gates_passed": passed, "run_finished": run.get("status") == "FINISHED",
        "validation_tag_passed": run.get("tags", {}).get("validation_status") == "PASSED",
        "workflow_execution_verified": matching_task,
    }
    result["promotion_verified"] = bool(
        registry.get("model_name") == "pharmashield.ml.demand_forecast"
        and registry.get("captured_at") and version.get("status") == "READY"
        and run.get("status") == "FINISHED" and run.get("tags", {}).get("validation_status") == "PASSED"
        and str(run.get("version")) == champion and passed and matching_task
    )
    return result
