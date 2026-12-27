from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


def test_hosted_dashboard_protects_pages_assets_and_api(demo_settings, tmp_path):
    (tmp_path / "index.html").write_text('<div id="root">dashboard</div>')
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "main.js").write_text('console.log("dashboard")')
    settings = replace(
        demo_settings, static_directory=str(tmp_path), require_auth=True,
        web_username="team", web_password="test-dashboard-password",
    )
    client = TestClient(create_app(settings=settings))
    for path in ["/", "/mlops", "/assets/main.js", "/api/overview", "/docs", "/openapi.json"]:
        assert client.get(path).status_code == 401
        assert client.get(path, auth=("team", "wrong")).status_code == 401
        assert client.get(path, auth=("team", "test-dashboard-password")).status_code == 200
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/api/missing", auth=("team", "test-dashboard-password")).status_code == 404
    assert client.get("/assets/missing.js", auth=("team", "test-dashboard-password")).status_code == 404
    assert client.get("/", headers={"Authorization": "Basic invalid-base64"}).status_code == 401


def test_hosted_app_requires_configured_authentication(demo_settings):
    with pytest.raises(ValueError, match="authentication requires"):
        create_app(settings=replace(demo_settings, require_auth=True, web_username="", web_password=""))
