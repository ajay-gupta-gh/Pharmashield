from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def demo_settings() -> Settings:
    return Settings(
        databricks_server_hostname="",
        databricks_http_path="",
        databricks_token="",
        databricks_catalog="pharmashield",
        data_mode_setting="demo",
        cache_ttl_seconds=60,
        log_level="WARNING",
    )


@pytest.fixture
def demo_client(demo_settings: Settings) -> TestClient:
    app = create_app(settings=demo_settings)
    return TestClient(app)
