import importlib.util
import json
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError

import pytest


@pytest.fixture
def capture_module():
    path = Path(__file__).resolve().parents[2] / "scripts/capture_metadata.py"
    spec = importlib.util.spec_from_file_location("capture_metadata", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_metadata_reader_uses_get_and_sanitizes_http_errors(capture_module, monkeypatch):
    methods = []
    def respond(request, timeout):
        methods.append(request.get_method())
        assert request.full_url.startswith("https://test.azuredatabricks.net/api/")
        return BytesIO(b'{"status":"ok"}')
    monkeypatch.setattr(capture_module, "urlopen", respond)
    reader = capture_module.MetadataReader("test.azuredatabricks.net", "unit-test-metadata-credential")
    assert reader.get("/api/2.1/test")["status"] == "ok"
    assert methods == ["GET"]
    def fail(request, timeout):
        raise HTTPError(request.full_url, 403, "sensitive upstream text", {}, None)
    monkeypatch.setattr(capture_module, "urlopen", fail)
    with pytest.raises(RuntimeError, match="HTTP 403") as error:
        reader.get("/api/2.1/test")
    assert "sensitive" not in str(error.value)


def test_capture_handles_empty_paginated_version_page_and_whitelists_metadata(capture_module, monkeypatch):
    reader = capture_module.MetadataReader("test.azuredatabricks.net", "unit-test-metadata-credential")
    requests = []
    def get(endpoint, **params):
        requests.append((endpoint, params))
        if endpoint.endswith("/versions"):
            if "page_token" not in params:
                return {"model_versions": [], "next_page_token": "next"}
            return {"model_versions": [{"version": 3, "run_id": "training", "status": "READY", "created_at": 1}]}
        if endpoint.endswith("/runs/get"):
            return {"run": {"info": {"status": "FINISHED"}, "data": {
                "metrics": [{"key": "challenger_WAPE", "value": 10}],
                "params": [{"key": "sensitive_parameter", "value": "private"}],
                "tags": [{"key": "validation_status", "value": "PASSED"}, {"key": "unneeded_tag", "value": "private"}],
            }}}
        if endpoint.endswith("/jobs/get"):
            return {"settings": {"name": "Test job"}}
        if endpoint.endswith("/runs/list"):
            return {"runs": []}
        return {"full_name": "pharmashield.ml.demand_forecast", "aliases": [{"alias_name": "demochampion", "version_num": 3}]}
    monkeypatch.setattr(reader, "get", get)
    result = reader.capture("pharmashield.ml.demand_forecast", 10)
    assert result["registry_evidence"]["versions"][0]["version"] == 3
    assert result["workflow_evidence"]["job_id"] == 10
    assert "private" not in json.dumps(result)
    assert any(params.get("page_token") == "next" for _, params in requests)


def test_metadata_capture_preserves_rows_and_export_timestamp(snapshot_settings, capture_module, monkeypatch):
    settings = replace(snapshot_settings, databricks_server_hostname="test.azuredatabricks.net",
                       databricks_http_path="/sql/1.0/warehouses/unitwarehouse", databricks_token="unit-test-metadata-credential")
    original = json.loads(settings.snapshot_file.read_text())
    monkeypatch.setattr(capture_module, "get_settings", lambda: settings)
    monkeypatch.setattr("sys.argv", ["capture_metadata.py"])
    monkeypatch.setattr(capture_module.MetadataReader, "capture", lambda *args: {"registry_evidence": {"captured_at": "2026-12-27T00:00:00Z"}})
    assert capture_module.main() == 0
    updated = json.loads(settings.snapshot_file.read_text())
    assert updated["tables"] == original["tables"]
    assert updated["exported_at"] == original["exported_at"]
    assert updated["reference_date"] == original["reference_date"]
    previous = settings.snapshot_file.read_bytes()
    def fail(*args):
        raise RuntimeError("Simulated metadata failure")
    monkeypatch.setattr(capture_module.MetadataReader, "capture", fail)
    with pytest.raises(RuntimeError, match="Simulated"):
        capture_module.main()
    assert settings.snapshot_file.read_bytes() == previous
