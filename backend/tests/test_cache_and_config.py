from __future__ import annotations

import logging
import time

from app.cache import TTLCache
from app.config import Settings
from app.logging_config import SecretRedactionFilter


def test_settings_placeholder_detection(tmp_path):
    s = Settings(
        databricks_server_hostname="adb-7405608494492851.11.azuredatabricks.net",
        databricks_http_path="/sql/1.0/warehouses/REPLACE_WITH_WAREHOUSE_ID",
        databricks_token="REPLACE_WITH_PERSONAL_ACCESS_TOKEN",
        data_mode_setting="auto",
        snapshot_path=str(tmp_path / "absent.json"),
    )
    assert s.databricks_credentials_present is False
    assert s.effective_mode == "demo"
    assert "DATABRICKS_HTTP_PATH" in s.missing_env_vars
    assert "DATABRICKS_TOKEN" in s.missing_env_vars


def test_settings_safe_summary_hides_token(tmp_path):
    secret = "dapi1234567890abcdef1234567890abcdef"
    s = Settings(
        databricks_server_hostname="adb-7405608494492851.11.azuredatabricks.net",
        databricks_http_path="/sql/1.0/warehouses/abc123",
        databricks_token=secret,
        data_mode_setting="auto",
        snapshot_path=str(tmp_path / "absent.json"),
    )
    summary = s.safe_summary()
    assert s.effective_mode == "demo"
    assert secret not in str(summary)
    assert secret not in repr(s)
    assert summary["token_configured"] is True


def test_ttl_cache_hit_and_expiry():
    cache = TTLCache(ttl_seconds=1)
    assert cache.get("k1") is None
    cache.set("k1", {"ok": True})
    assert cache.get("k1") == {"ok": True}
    time.sleep(1.05)
    assert cache.get("k1") is None
    stats = cache.stats()
    assert stats["hits"] == 1
    assert stats["misses"] == 2


def test_secret_redaction_filter():
    secret = "dapiABCDEFGHIJKLMNOPQRSTUVWXYZ123456"
    flt = SecretRedactionFilter(extra_secrets=[secret])
    rec = logging.LogRecord("test", logging.INFO, "", 1, f"Connecting with token={secret}", (), None)
    assert flt.filter(rec) is True
    assert secret not in rec.getMessage()
    assert "[REDACTED]" in rec.getMessage()
