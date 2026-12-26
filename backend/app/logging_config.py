from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Iterable

_TOKEN_PATTERNS = (
    re.compile(r"dapi[a-zA-Z0-9]{16,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE),
    re.compile(r"(DATABRICKS_TOKEN|access_token|token)\s*[:=]\s*['\"]?[^\s'\",}]+", re.IGNORECASE),
)


class SecretRedactionFilter(logging.Filter):
    """Ensure Databricks PATs and tokens are never emitted to logs."""

    def __init__(self, extra_secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._extra_secrets = [s for s in extra_secrets if s and len(s) >= 8]

    def _redact(self, text: str) -> str:
        result = text
        for secret in self._extra_secrets:
            result = result.replace(secret, "[REDACTED]")
        for pattern in _TOKEN_PATTERNS:
            result = pattern.sub("[REDACTED]", result)
        return result

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        redacted = self._redact(message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


class JsonLogFormatter(logging.Formatter):
    """Structured JSON log formatter for DataOps/MLOps observability."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key in ("request_id", "method", "path", "status_code", "duration_ms", "data_mode", "table"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exception_type"] = record.exc_info[0].__name__ if record.exc_info[0] else "Exception"
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO", extra_secrets: Iterable[str] = ()) -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    handler.addFilter(SecretRedactionFilter(extra_secrets=extra_secrets))

    root.handlers.clear()
    root.addHandler(handler)
