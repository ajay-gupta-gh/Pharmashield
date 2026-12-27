from datetime import datetime, timedelta, timezone

import pytest

from app.services.rollback_evidence import corroborate_rollbacks


def fixture():
    base = datetime(2026, 12, 25, tzinfo=timezone.utc)
    epoch = int(base.timestamp() * 1000)
    event = {"event_time": (base + timedelta(milliseconds=450)).isoformat(), "failed_version": "2", "rollback_target": "1",
             "model_alias": "DemoChampion", "reason": "SIMULATED_DEPLOYMENT_FAILURE", "status": "SUCCESS"}
    def cell(start, finish, source, outputs):
        return {"source": source, "outputs": outputs,
                "metadata": {"application/vnd.databricks.v1+cell": {"startTime": epoch + start, "finishTime": epoch + finish}}}
    html = '<table><tr>' + ''.join('<th>' + key + '</th>' for key in event) + '</tr><tr>' + ''.join('<td>' + value + '</td>' for value in event.values()) + '</tr></table>'
    cells = [
        cell(0, 100, "", [{"output_type": "stream", "text": "Active demo version: 2\nRollback target: 1"}]),
        cell(200, 300, "client.set_registered_model_alias()\nrestored = client.get_model_version_by_alias()\nassert str(restored.version) == str(previous)",
             [{"output_type": "stream", "text": "Rollback successful\nRestored version: 1"}]),
        cell(400, 500, "", [{"output_type": "display_data", "data": {"text/html": html}}]),
    ]
    return {"cells": cells}, event


def test_saved_notebook_outputs_bind_readback_and_audit_row_to_historical_event():
    notebook, event = fixture()
    evidence = corroborate_rollbacks(notebook, [event], "2026-12-27T00:00:00Z")
    assert len(evidence) == 1
    assert evidence[0]["historical_execution_verified"] is True
    assert evidence[0]["restored_version_readback"] == "1"
    assert evidence[0]["event_time"] == event["event_time"]


@pytest.mark.parametrize("problem", ["wrong_readback", "missing_assert", "execution_error", "wrong_alias", "wrong_audit_time", "missing_timing", "different_audit_row"])
def test_historical_verification_rejects_incomplete_or_mismatched_evidence(problem):
    notebook, event = fixture()
    if problem == "wrong_readback":
        notebook["cells"][1]["outputs"][0]["text"] = "Rollback successful\nRestored version: 10"
    elif problem == "missing_assert":
        notebook["cells"][1]["source"] = "client.set_registered_model_alias()\nclient.get_model_version_by_alias()"
    elif problem == "execution_error":
        notebook["cells"][1]["outputs"].append({"output_type": "error"})
    elif problem == "wrong_alias":
        event["model_alias"] = "AnotherAlias"
    elif problem == "wrong_audit_time":
        event["event_time"] = "2026-12-25T01:00:00Z"
    elif problem == "missing_timing":
        notebook["cells"][1]["metadata"] = {}
    else:
        notebook["cells"][2]["outputs"][0]["data"]["text/html"] = "<table><tr><td>Different event</td></tr></table>"
    assert corroborate_rollbacks(notebook, [event], "2026-12-27T00:00:00Z") == []
