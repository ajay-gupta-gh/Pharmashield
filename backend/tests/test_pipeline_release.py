import gzip
import importlib.util
import json
import zipfile
from pathlib import Path

import pytest


def load_script(name):
    path = Path(__file__).resolve().parents[2] / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def code_package(tmp_path):
    target = tmp_path / "code.zip"
    with zipfile.ZipFile(target, "w") as archive:
        for path in ("startup.py", "requirements.txt", "backend/app/main.py", "frontend/dist/index.html"):
            archive.writestr(path, "fixture")
        archive.writestr("build-info.json", json.dumps({"source_version": "a" * 40, "includes_snapshot": False, "build_id": "123"}))
    return target


def test_release_attaches_valid_snapshot_without_changing_source_data(snapshot_settings, code_package, tmp_path):
    module = load_script("prepare_release")
    snapshot = snapshot_settings.snapshot_file.read_bytes()
    protected = tmp_path / "snapshot.json.gz"
    protected.write_bytes(gzip.compress(snapshot))
    output = tmp_path / "release.zip"
    module.compose_release(code_package, protected, output, "a" * 40)
    with zipfile.ZipFile(output) as release:
        assert release.read("snapshots/pharmashield.json") == snapshot
        assert release.read("build-info.json") == zipfile.ZipFile(code_package).read("build-info.json")
        assert not any(".env" in name for name in release.namelist())
    with zipfile.ZipFile(code_package) as code:
        assert "snapshots/pharmashield.json" not in code.namelist()


@pytest.mark.parametrize("entry", [".env", "../.env", "/absolute/path", "frontend/dist/../.env", "backend/app\\.env", "snapshots/pharmashield.json", "backend/app/data/private.json", "backend/app/data/raw-sales.csv"])
def test_release_rejects_secret_unexpected_or_unsafe_code_entries(entry, snapshot_settings, code_package, tmp_path):
    module = load_script("prepare_release")
    with zipfile.ZipFile(code_package, "a") as code:
        code.writestr(entry, "unexpected file")
    output = tmp_path / "release.zip"
    output.write_bytes(b"previous release")
    with pytest.raises(ValueError, match="unsafe paths"):
        module.compose_release(code_package, snapshot_settings.snapshot_file, output, "a" * 40)
    assert output.read_bytes() == b"previous release"


def test_release_rejects_mismatched_commit_and_invalid_snapshot(snapshot_settings, code_package, tmp_path):
    module = load_script("prepare_release")
    output = tmp_path / "release.zip"
    with pytest.raises(ValueError, match="source commit"):
        module.compose_release(code_package, snapshot_settings.snapshot_file, output, "b" * 40)
    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"not":"a Databricks snapshot"}')
    with pytest.raises(ValueError, match="invalid"):
        module.compose_release(code_package, invalid, output, "a" * 40)
    assert not output.exists()


def test_release_preserves_only_allowlisted_disease_assets(snapshot_settings, code_package, tmp_path):
    module = load_script("prepare_release")
    assets = {f"backend/app/data/{name}.json": json.dumps({"format_version": 1, "fixture": name})
              for name in ["idsp_outbreaks", "disease_medicines", "disease_model"]}
    with zipfile.ZipFile(code_package, "a") as archive:
        for name, content in assets.items(): archive.writestr(name, content)
    output = tmp_path / "release-with-disease.zip"
    module.compose_release(code_package, snapshot_settings.snapshot_file, output, "a" * 40)
    with zipfile.ZipFile(output) as archive:
        for name, content in assets.items(): assert archive.read(name).decode() == content


def test_code_only_packaging_requires_no_snapshot_and_excludes_private_files(tmp_path, monkeypatch, demo_settings):
    module = load_script("package_deployment")
    root = tmp_path / "project"
    for directory in (root / "frontend/dist", root / "backend/app", root / "deployment"):
        directory.mkdir(parents=True)
    (root / "frontend/dist/index.html").write_text("dashboard")
    (root / "backend/app/main.py").write_text("app = None")
    (root / "backend/requirements.txt").write_text("fastapi")
    (root / "deployment/startup.py").write_text("app = None")
    (root / ".env.production").write_text("PRIVATE_CONFIGURATION=local-only")
    output = tmp_path / "code.zip"
    monkeypatch.setattr(module, "ROOT", root)
    monkeypatch.setattr(module, "get_settings", lambda: demo_settings)
    monkeypatch.setattr(module, "SnapshotClient", lambda *args: pytest.fail("CI attempted to load production data"))
    monkeypatch.setattr("sys.argv", ["package_deployment.py", "--without-snapshot", "--output", str(output), "--source-version", "a" * 40])
    assert module.main() == 0
    with zipfile.ZipFile(output) as archive:
        assert archive.namelist() == ["startup.py", "requirements.txt", "build-info.json", "backend/app/main.py", "frontend/dist/index.html"]
        assert json.loads(archive.read("build-info.json"))["includes_snapshot"] is False


def test_post_deployment_smoke_requires_healthy_process_and_protected_api(monkeypatch):
    module = load_script("smoke_deployment")
    def get(url):
        return (200, {}, b'{"status":"ok"}') if url.endswith("/healthz") else (401, {"WWW-Authenticate": 'Basic realm="PharmaShield AI"'}, b'{}')
    monkeypatch.setattr(module, "get", get)
    module.check("https://example.azurewebsites.net")
    monkeypatch.setattr(module, "get", lambda url: (200, {}, b'{"status":"ok"}'))
    with pytest.raises(RuntimeError, match="authentication"):
        module.check("https://example.azurewebsites.net")


def test_smoke_check_rejects_credentials_in_url_before_request(monkeypatch):
    module = load_script("smoke_deployment")
    monkeypatch.setattr(module, "get", lambda *args: pytest.fail("Invalid URL was requested"))
    with pytest.raises(ValueError, match="without credentials"):
        module.check("https://user:password@example.azurewebsites.net")
