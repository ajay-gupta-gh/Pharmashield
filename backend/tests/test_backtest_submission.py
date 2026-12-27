import importlib.util
import json
from pathlib import Path

import pytest


@pytest.fixture
def runner(tmp_path, monkeypatch, demo_settings):
    spec = importlib.util.spec_from_file_location("backtest_runner", Path(__file__).resolve().parents[2] / "scripts/run_recursive_backtest.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.STATE_FILE = tmp_path / "run.json"
    monkeypatch.setattr(module, "get_settings", lambda: demo_settings)
    return module


def test_backtest_submission_requires_cost_approval_before_any_request(runner, monkeypatch):
    monkeypatch.setattr("sys.argv", ["run_recursive_backtest.py"])
    monkeypatch.setattr(runner, "request", lambda *a, **k: pytest.fail("Unapproved cloud request"))
    with pytest.raises(SystemExit) as error:
        runner.main()
    assert error.value.code == 2
    assert not runner.STATE_FILE.exists()


def test_confirmed_run_cannot_be_submitted_again(runner, monkeypatch):
    runner.STATE_FILE.write_text(json.dumps({"run_id": 10, "notebook_uploaded": True}))
    monkeypatch.setattr("sys.argv", ["run_recursive_backtest.py", "--allow-cloud", "--complete-submission"])
    monkeypatch.setattr(runner, "request", lambda *a, **k: pytest.fail("Duplicate compute submission"))
    with pytest.raises(SystemExit, match="no confirmed run ID"):
        runner.main()


def test_rejected_submission_reuses_exact_payload_and_idempotency_key(runner, monkeypatch):
    payload = {"idempotency_token": "one-approved-submission", "timeout_seconds": 600,
               "tasks": [{"max_retries": 0}], "performance_target": "STANDARD"}
    runner.STATE_FILE.write_text(json.dumps({"notebook_uploaded": True, "payload": payload}))
    monkeypatch.setattr("sys.argv", ["run_recursive_backtest.py", "--allow-cloud", "--complete-submission"])
    calls = []
    def request(settings, endpoint, body):
        calls.append((endpoint, body))
        return {"run_id": 123}
    monkeypatch.setattr(runner, "request", request)
    assert runner.main() == 0
    assert calls == [("/api/2.2/jobs/runs/submit", payload)]
    assert json.loads(runner.STATE_FILE.read_text())["run_id"] == 123


def test_completed_backtest_attaches_failed_coverage_without_changing_table_rows(runner, snapshot_settings):
    from app.services.data_service import PharmaShieldDataService
    original = json.loads(snapshot_settings.snapshot_file.read_text())
    saved = {"run_id": 123, "latest_status": {"state": {"result_state": "SUCCESS"}}, "report": {
        "kind": "readonly_recursive_backtest", "model_uri": "models:/pharmashield.ml.demand_forecast/1",
        "reference_date": "2025-12-31", "gates_passed": False,
        "horizons": [{"horizon_day": day, "status": "BELOW_TARGET", "coverage_pct": 50} for day in range(1, 8)],
    }}
    runner.attach_report(snapshot_settings, saved)
    updated = json.loads(snapshot_settings.snapshot_file.read_text())
    assert updated["tables"] == original["tables"]
    assert updated["exported_at"] == original["exported_at"]
    response = PharmaShieldDataService(snapshot_settings).get_forecasts()
    assert response.recursive_validation["report"]["gates_passed"] is False
    assert response.recursive_validation["run_id"] == 123


def test_failed_compute_run_cannot_attach_validation_evidence(runner, snapshot_settings):
    original = snapshot_settings.snapshot_file.read_bytes()
    saved = {"latest_status": {"state": {"result_state": "FAILED"}}, "report": {}}
    with pytest.raises(RuntimeError, match="completed successful"):
        runner.attach_report(snapshot_settings, saved)
    assert snapshot_settings.snapshot_file.read_bytes() == original
