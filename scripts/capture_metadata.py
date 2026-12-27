"""Refresh saved workflow and model evidence through read-only management APIs.

No SQL, warehouse starts, notebook execution, or model/alias changes are made.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import get_settings
from app.snapshot import SnapshotClient
from app.services.rollback_evidence import corroborate_rollbacks


class MetadataReader:
    def __init__(self, hostname: str, token: str) -> None:
        self.hostname = hostname.removeprefix("https://").rstrip("/")
        if "/" in self.hostname or not self.hostname.endswith(".azuredatabricks.net"):
            raise ValueError("Expected an Azure Databricks workspace hostname")
        self.token = token

    def get(self, endpoint: str, **params):
        query = "?" + urlencode(params) if params else ""
        request = Request("https://" + self.hostname + endpoint + query, headers={"Authorization": "Bearer " + self.token}, method="GET")
        try:
            with urlopen(request, timeout=30) as response:
                return json.load(response)
        except HTTPError as error:
            raise RuntimeError(f"Metadata API returned HTTP {error.code}; previous snapshot is preserved.") from None
        except URLError:
            raise RuntimeError("Metadata API could not be reached; previous snapshot is preserved.") from None

    def capture(self, model_name: str, job_id: int):
        captured_at = datetime.now(timezone.utc).isoformat()
        model_path = "/api/2.1/unity-catalog/models/" + quote(model_name, safe=".")
        model = self.get(model_path, include_aliases="true")
        versions, token = [], None
        for _ in range(20):
            page = self.get(model_path + "/versions", **({"page_token": token} if token else {}))
            versions.extend(page.get("model_versions", []))
            token = page.get("next_page_token")
            if not token:
                break
        if token:
            raise RuntimeError("Model version pagination limit reached; previous snapshot is preserved.")
        # Fetch the champion's run plus the baseline. Other versions stay visible as registry metadata.
        aliases = [{"alias_name": row["alias_name"], "version_num": row["version_num"]} for row in model.get("aliases", [])]
        selected = {"1"} | {str(row["version_num"]) for row in aliases if row["alias_name"].lower() == "demochampion"}
        runs = []
        for version in versions:
            if str(version["version"]) not in selected or not version.get("run_id"):
                continue
            run = self.get("/api/2.0/mlflow/runs/get", run_id=version["run_id"])["run"]
            data = run.get("data", {})
            runs.append({
                "version": str(version["version"]), "run_id": version["run_id"], "status": run.get("info", {}).get("status"),
                "start_time": run.get("info", {}).get("start_time"), "end_time": run.get("info", {}).get("end_time"),
                "metrics": {row["key"]: row["value"] for row in data.get("metrics", []) if row["key"] in {"MAE", "RMSE", "WAPE", "champion_WAPE", "challenger_WAPE", "improvement_percent"}},
                "params": {row["key"]: row["value"] for row in data.get("params", []) if row["key"] in {"scenario", "previous_model_version"}},
                "tags": {row["key"]: row["value"] for row in data.get("tags", []) if row["key"] in {"validation_status", "mlflow.databricks.jobID", "mlflow.databricks.jobRunID"}},
            })
        job = self.get("/api/2.1/jobs/get", job_id=job_id)
        workflow_runs = self.get("/api/2.1/jobs/runs/list", job_id=job_id, limit=5, expand_tasks="true").get("runs", [])
        def state(value):
            return {key: value[key] for key in ("life_cycle_state", "result_state") if key in value}
        workflow = {"job_id": job_id, "job_name": job.get("settings", {}).get("name"), "captured_at": captured_at,
                    "runs": [{"run_id": row["run_id"], "start_time": row.get("start_time"), "state": state(row.get("state", {})),
                              "tasks": [{"task_key": task["task_key"], "run_id": task.get("run_id"), "state": state(task.get("state", {}))} for task in row.get("tasks", [])]} for row in workflow_runs]}
        registry = {"model_name": model.get("full_name"), "captured_at": captured_at, "aliases": aliases,
                    "versions": [{key: row.get(key) for key in ("version", "run_id", "status", "created_at")} for row in versions], "training_runs": runs}
        return {"workflow_evidence": workflow, "registry_evidence": registry}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job-id", type=int, default=435474760095785)
    parser.add_argument("--include-rollback", action="store_true", help="Also correlate saved rollback notebook outputs with existing snapshot audit rows")
    args = parser.parse_args()
    settings = get_settings()
    snapshot = SnapshotClient(settings)
    if snapshot.error:
        raise SystemExit(snapshot.error)
    if not settings.databricks_credentials_present:
        raise SystemExit("Configure the Databricks workspace credentials locally before capturing metadata.")
    reader = MetadataReader(settings.databricks_server_hostname, settings.databricks_token)
    evidence = reader.capture(settings.databricks_catalog + ".ml.demand_forecast", args.job_id)
    destination = settings.snapshot_file
    original = destination.read_bytes()
    bundle = json.loads(original)
    if args.include_rollback:
        exported = reader.get("/api/2.0/workspace/export", path="/PharmaShield-AI/10_model_rollback", format="JUPYTER")
        notebook = json.loads(base64.b64decode(exported["content"]))
        events = bundle["tables"].get(settings.databricks_catalog + ".gold.rollback_events", {}).get("rows", [])
        evidence["rollback_evidence"] = corroborate_rollbacks(notebook, events, datetime.now(timezone.utc).isoformat())
    bundle.update(evidence)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent, delete=False) as output:
            temporary = Path(output.name)
            json.dump(bundle, output, allow_nan=False)
            output.flush()
            os.fsync(output.fileno())
        if destination.read_bytes() != original:
            raise RuntimeError("Snapshot changed during metadata capture; refusing to overwrite it.")
        os.replace(temporary, destination)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()
    print("Saved workflow and registry metadata. Table rows and export timestamp are unchanged.")
    print("No SQL compute, training, or model changes were performed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
