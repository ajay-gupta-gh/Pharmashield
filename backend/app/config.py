from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

from dotenv import load_dotenv

# Load project-root .env if present (never override explicit environment vars)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = PROJECT_ROOT / ".env"
if ENV_PATH.exists():
    load_dotenv(dotenv_path=ENV_PATH, override=False)

_PLACEHOLDER_MARKERS = (
    "REPLACE_WITH_",
    "YOUR_",
    "<",
    "CHANGEME",
    "EXAMPLE",
)


def _is_configured_value(value: str) -> bool:
    cleaned = value.strip()
    if not cleaned:
        return False
    upper = cleaned.upper()
    return not any(marker in upper for marker in _PLACEHOLDER_MARKERS)


@dataclass(frozen=True)
class Settings:
    """Server-side application settings with secret-safe representation."""

    databricks_server_hostname: str = field(
        default_factory=lambda: os.getenv("DATABRICKS_SERVER_HOSTNAME", "").strip()
    )
    databricks_http_path: str = field(
        default_factory=lambda: os.getenv("DATABRICKS_HTTP_PATH", "").strip()
    )
    databricks_token: str = field(
        default_factory=lambda: os.getenv("DATABRICKS_TOKEN", "").strip(),
        repr=False,
    )
    databricks_catalog: str = field(
        default_factory=lambda: os.getenv("DATABRICKS_CATALOG", "pharmashield").strip() or "pharmashield"
    )
    data_mode_setting: str = field(
        default_factory=lambda: os.getenv("PHARMASHIELD_DATA_MODE", "auto").strip().lower() or "auto"
    )
    snapshot_path: str = field(
        default_factory=lambda: os.getenv("PHARMASHIELD_SNAPSHOT_PATH", "snapshots/pharmashield.json").strip()
    )
    static_directory: str = field(default_factory=lambda: os.getenv("PHARMASHIELD_STATIC_DIR", "").strip())
    require_auth: bool = field(default_factory=lambda: os.getenv("PHARMASHIELD_REQUIRE_AUTH", "false").lower() == "true")
    web_username: str = field(default_factory=lambda: os.getenv("PHARMASHIELD_WEB_USERNAME", "").strip())
    web_password: str = field(default_factory=lambda: os.getenv("PHARMASHIELD_WEB_PASSWORD", ""), repr=False)
    cache_ttl_seconds: int = field(
        default_factory=lambda: max(0, int(os.getenv("QUERY_CACHE_TTL_SECONDS", "60")))
    )
    cors_origins_raw: str = field(
        default_factory=lambda: os.getenv(
            "CORS_ORIGINS",
            "http://localhost:4175,http://127.0.0.1:4175,http://localhost:5173,http://127.0.0.1:5173",
        )
    )
    log_level: str = field(
        default_factory=lambda: os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO"
    )
    app_version: str = "1.0.0"
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", "").strip(), repr=False)
    assistant_provider: str = field(default_factory=lambda: os.getenv("PHARMASHIELD_ASSISTANT_PROVIDER", "local").strip().lower())
    assistant_model: str = field(default_factory=lambda: os.getenv("PHARMASHIELD_ASSISTANT_MODEL", "gpt-5.4-mini").strip())

    @property
    def assistant_enabled(self) -> bool:
        return self.assistant_provider in {"auto", "openai"} and _is_configured_value(self.openai_api_key)

    @property
    def cors_origins(self) -> List[str]:
        origins = [origin.strip() for origin in self.cors_origins_raw.split(",") if origin.strip()]
        return origins or ["http://localhost:4175", "http://127.0.0.1:4175"]

    @property
    def has_hostname(self) -> bool:
        return _is_configured_value(self.databricks_server_hostname)

    @property
    def has_http_path(self) -> bool:
        return _is_configured_value(self.databricks_http_path)

    @property
    def has_token(self) -> bool:
        return _is_configured_value(self.databricks_token)

    @property
    def databricks_credentials_present(self) -> bool:
        return self.has_hostname and self.has_http_path and self.has_token

    @property
    def missing_env_vars(self) -> List[str]:
        missing: List[str] = []
        if not self.has_hostname:
            missing.append("DATABRICKS_SERVER_HOSTNAME")
        if not self.has_http_path:
            missing.append("DATABRICKS_HTTP_PATH")
        if not self.has_token:
            missing.append("DATABRICKS_TOKEN")
        return missing

    @property
    def effective_mode(self) -> str:
        """Auto mode uses local data. Live SQL requires explicit selection."""
        if self.data_mode_setting not in {"auto", "live", "snapshot", "demo"}:
            raise ValueError("PHARMASHIELD_DATA_MODE must be auto, live, snapshot, or demo")
        if self.data_mode_setting != "auto":
            return self.data_mode_setting
        return "snapshot" if self.snapshot_file.is_file() else "demo"

    @property
    def snapshot_file(self) -> Path:
        path = Path(self.snapshot_path).expanduser()
        return path if path.is_absolute() else PROJECT_ROOT / path

    def safe_summary(self) -> dict:
        """Return non-sensitive config metadata safe for API responses and logs."""
        return {
            "effective_mode": self.effective_mode,
            "configured_mode": self.data_mode_setting,
            "catalog": self.databricks_catalog,
            "server_hostname": self.databricks_server_hostname if self.has_hostname else None,
            "http_path_configured": self.has_http_path,
            "token_configured": self.has_token,
            "missing_env_vars": self.missing_env_vars,
            "cache_ttl_seconds": self.cache_ttl_seconds,
        }


def get_settings() -> Settings:
    return Settings()
