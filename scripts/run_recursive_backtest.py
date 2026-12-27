"""Submit one explicitly approved read-only backtest, or inspect its existing run.

Submission is recorded locally before the request. It never automatically retries
or submits another run. --status only reads management APIs.
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import get_settings
from app.snapshot import SnapshotClient

STATE_FILE = ROOT / "local_evidence" / "recursive-backtest-run.json"


def attach_report(settings, saved):
    report = saved.get("report", {})
    if saved.get("latest_status", {}).get("state", {}).get("result_state") != "SUCCESS":
        raise RuntimeError("Only a completed successful run's validation output can be attached")
    snapshot = SnapshotClient(settings)
    if snapshot.error or report.get("reference_date") != snapshot.reference_date or report.get("model_uri") != "models:/pharmashield.ml.demand_forecast/1":
        raise RuntimeError("Backtest model or reference date differs from the saved snapshot")
    if report.get("kind") != "readonly_recursive_backtest" or len(report.get("horizons", [])) != 7:
        raise RuntimeError("Backtest output is incomplete")
    destination = settings.snapshot_file
    original = destination.read_bytes()
    bundle = json.loads(original)
    bundle["recursive_validation"] = {"run_id": saved["run_id"], "captured_at": datetime.now(timezone.utc).isoformat(), "report": report}
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent, delete=False) as output:
            temporary = Path(output.name)
            json.dump(bundle, output, allow_nan=False)
            output.flush()
            os.fsync(output.fileno())
        if destination.read_bytes() != original:
            raise RuntimeError("Snapshot changed during report attachment")
        os.replace(temporary, destination)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()


def request(settings, endpoint, payload=None, **params):
    if payload is not None and endpoint not in {"/api/2.0/workspace/import", "/api/2.2/jobs/runs/submit"}:
        raise ValueError("Only notebook import and one-time job submission are permitted")
    query = "?" + urlencode(params) if params else ""
    hostname = settings.databricks_server_hostname.removeprefix("https://").rstrip("/")
    if "/" in hostname or not hostname.endswith(".azuredatabricks.net"):
        raise ValueError("Expected an Azure Databricks workspace hostname")
    body = json.dumps(payload).encode() if payload is not None else None
    call = Request("https://" + hostname + endpoint + query, data=body,
                   headers={"Authorization": "Bearer " + settings.databricks_token, "Content-Type": "application/json"},
                   method="POST" if payload is not None else "GET")
    try:
        with urlopen(call, timeout=60) as response:
            return json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"Databricks returned HTTP {error.code}. No automatic retry or second run will be submitted.") from None
    except URLError:
        raise RuntimeError("Databricks request did not complete. Inspect the saved submission state before taking further action.") from None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-cloud", action="store_true", help="Confirm approval for one compute run")
    parser.add_argument("--status", action="store_true", help="Read the previously submitted run without starting compute")
    parser.add_argument("--attach-report", action="store_true", help="Attach successful validation output to the local snapshot; requires --status")
    parser.add_argument("--complete-submission", action="store_true", help="Complete a rejected submission with its original idempotency token")
    args = parser.parse_args()
    if args.attach_report and not args.status:
        parser.error("--attach-report requires --status")
    if not args.status and not args.allow_cloud:
        parser.error("A backtest requires approved compute costs. Pass --allow-cloud only after approval.")
    settings = get_settings()
    if args.status:
        saved = json.loads(STATE_FILE.read_text())
        run_id = saved.get("run_id")
        if not run_id:
            raise SystemExit("No confirmed run ID is saved. Inspect the submission state; do not submit another run.")
        run = request(settings, "/api/2.1/jobs/runs/get", run_id=run_id)
        tasks = run.get("tasks", [])
        summary = {"run_id": run_id, "state": run.get("state"),
                   "tasks": [{"run_id": task.get("run_id"), "state": task.get("state")} for task in tasks]}
        saved["latest_status"] = summary
        if run.get("state", {}).get("life_cycle_state") in {"TERMINATED", "SKIPPED", "INTERNAL_ERROR"} and tasks:
            output = request(settings, "/api/2.1/jobs/runs/get-output", run_id=tasks[0]["run_id"])
            if output.get("notebook_output", {}).get("result"):
                result = json.loads(output["notebook_output"]["result"])
                if result.get("kind") != "readonly_recursive_backtest":
                    raise RuntimeError("Unexpected validation output format")
                saved["report"] = result
                summary["report"] = result
            elif output.get("error"):
                saved["execution_error"] = output["error"]
                summary["execution_error"] = output["error"]
        STATE_FILE.write_text(json.dumps(saved, indent=2, allow_nan=False))
        if args.attach_report:
            attach_report(settings, saved)
            summary["attached_to_snapshot"] = True
        print(json.dumps(summary, allow_nan=False))
        return 0
    if args.complete_submission:
        saved = json.loads(STATE_FILE.read_text())
        if saved.get("run_id") or not saved.get("notebook_uploaded"):
            raise SystemExit("Submission recovery requires an uploaded notebook and no confirmed run ID.")
        run = request(settings, "/api/2.2/jobs/runs/submit", saved["payload"])
        saved["run_id"] = run["run_id"]
        STATE_FILE.write_text(json.dumps(saved, indent=2))
        print(json.dumps({"run_id": saved["run_id"], "performance_target": "STANDARD", "timeout_seconds": 600, "automatic_retries": 0}))
        return 0
    if STATE_FILE.exists():
        raise SystemExit("A backtest submission is already recorded. Use --status; another run requires separate approval.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    notebook_path = "/PharmaShield-AI/11_readonly_recursive_backtest_" + stamp
    source = (ROOT / "databricks_validation" / "11_readonly_recursive_backtest.py").read_bytes()
    token = str(uuid.uuid4())
    payload = {"run_name": "PharmaShield_ReadOnly_Backtest_" + stamp, "idempotency_token": token,
               "timeout_seconds": 600, "performance_target": "STANDARD",
               "tasks": [{"task_key": "readonly_recursive_backtest", "timeout_seconds": 600, "max_retries": 0,
                          "notebook_task": {"notebook_path": notebook_path, "source": "WORKSPACE"}}]}
    STATE_FILE.parent.mkdir(exist_ok=True, mode=0o700)
    saved = {"notebook_path": notebook_path, "submitted_at": datetime.now(timezone.utc).isoformat(), "payload": payload}
    with STATE_FILE.open("x") as output:
        json.dump(saved, output, indent=2)
    request(settings, "/api/2.0/workspace/import", {"path": notebook_path, "format": "SOURCE", "language": "PYTHON",
                                                  "content": base64.b64encode(source).decode(), "overwrite": False})
    saved["notebook_uploaded"] = True
    STATE_FILE.write_text(json.dumps(saved, indent=2))
    run = request(settings, "/api/2.2/jobs/runs/submit", payload)
    saved["run_id"] = run["run_id"]
    STATE_FILE.write_text(json.dumps(saved, indent=2))
    print(json.dumps({"run_id": saved["run_id"], "notebook_path": notebook_path, "performance_target": "STANDARD", "timeout_seconds": 600, "automatic_retries": 0}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
