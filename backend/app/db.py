from __future__ import annotations

import logging
import json
import re
from urllib.request import Request, urlopen
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional, Tuple

from app.cache import TTLCache
from app.config import Settings

logger = logging.getLogger(__name__)

# Read-only SQL guardrail: only allow SELECT / WITH / DESCRIBE / SHOW
_ALLOWED_FIRST_TOKENS = {"SELECT", "WITH", "DESCRIBE", "SHOW", "EXPLAIN"}
_FORBIDDEN_KEYWORDS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|TRUNCATE|REPLACE|GRANT|REVOKE|COPY|OPTIMIZE|VACUUM|RESTORE|SET|USE)\b",
    re.IGNORECASE,
)
_SAFE_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# Exact existing Unity Catalog tables
EXPECTED_TABLES: List[Tuple[str, str]] = [
    ("bronze", "sales"),
    ("silver", "sales"),
    ("quarantine", "sales"),
    ("silver", "inventory"),
    ("silver", "suppliers"),
    ("gold", "inventory_summary"),
    ("gold", "forecasting_features"),
    ("gold", "model_predictions"),
    ("gold", "demand_forecasts"),
    ("gold", "shortage_risk"),
    ("gold", "inventory_transfers"),
    ("gold", "expiry_risk"),
    ("gold", "model_monitoring"),
    ("gold", "rollback_events"),
]


class ReadOnlyViolationError(ValueError):
    """Raised when a non-read-only SQL statement is attempted."""


class DatabricksConnectionError(RuntimeError):
    """Raised on sanitized Databricks SQL connectivity failures."""


def assert_read_only_sql(query: str) -> None:
    stripped = query.strip().lstrip("(").strip()
    # Strip leading single-line comments
    lines = [line for line in stripped.splitlines() if not line.strip().startswith("--")]
    cleaned = "\n".join(lines).strip()
    if not cleaned:
        raise ReadOnlyViolationError("Empty SQL query is not permitted.")
    # Disallow multi-statement queries
    body_without_trailing_semi = cleaned.rstrip(";").strip()
    if ";" in body_without_trailing_semi:
        raise ReadOnlyViolationError("Multiple SQL statements are not permitted.")
    first_token = body_without_trailing_semi.split(None, 1)[0].upper()
    if first_token not in _ALLOWED_FIRST_TOKENS:
        raise ReadOnlyViolationError(f"Only read-only SQL statements are permitted (got {first_token}).")
    if _FORBIDDEN_KEYWORDS.search(body_without_trailing_semi):
        raise ReadOnlyViolationError("SQL statement contains a disallowed mutating keyword.")


def validate_table_ref(catalog: str, schema: str, table: str) -> str:
    for part in (catalog, schema, table):
        if not _SAFE_IDENTIFIER.match(part):
            raise ValueError(f"Invalid Unity Catalog identifier: {part!r}")
    return f"`{catalog}`.`{schema}`.`{table}`"


def sanitize_error(exc: Exception) -> str:
    """Strip potential secrets or sensitive internal stack details from error strings."""
    msg = str(exc)
    msg = re.sub(r"dapi[a-zA-Z0-9]{10,}", "[REDACTED]", msg)
    msg = re.sub(r"Bearer\s+\S+", "Bearer [REDACTED]", msg, flags=re.IGNORECASE)
    if len(msg) > 240:
        msg = msg[:240] + "..."
    return f"{exc.__class__.__name__}: {msg}"


class DatabricksClient:
    """Read-only Databricks SQL Warehouse connector with schema inspection and TTL caching."""

    def __init__(self, settings: Settings, cache: TTLCache) -> None:
        self._settings = settings
        self._cache = cache
        self._schema_cache: Dict[str, List[str]] = {}

    @property
    def catalog(self) -> str:
        return self._settings.databricks_catalog

    def full_table_name(self, schema: str, table: str) -> str:
        return validate_table_ref(self.catalog, schema, table)

    def display_table_name(self, schema: str, table: str) -> str:
        return f"{self.catalog}.{schema}.{table}"

    @contextmanager
    def _connection(self) -> Iterator[Any]:
        if not self._settings.databricks_credentials_present:
            missing = ", ".join(self._settings.missing_env_vars)
            raise DatabricksConnectionError(f"Missing Databricks environment variables: {missing}")
        try:
            from databricks import sql as databricks_sql  # type: ignore
        except ImportError as exc:
            raise DatabricksConnectionError(
                "databricks-sql-connector package is not installed."
            ) from exc

        conn = None
        try:
            warehouse = re.fullmatch(r"/sql/1\.0/warehouses/([A-Za-z0-9]+)", self._settings.databricks_http_path)
            if not warehouse:
                raise DatabricksConnectionError("Expected a SQL warehouse HTTP path.")
            request = Request(
                f"https://{self._settings.databricks_server_hostname}/api/2.0/sql/warehouses/{warehouse.group(1)}",
                headers={"Authorization": f"Bearer {self._settings.databricks_token}"},
            )
            with urlopen(request, timeout=15) as response:
                state = json.load(response).get("state")
            if state != "RUNNING":
                raise DatabricksConnectionError(
                    "SQL warehouse is not running. Start it manually after approving cloud costs, or use local snapshot mode."
                )
            conn = databricks_sql.connect(
                server_hostname=self._settings.databricks_server_hostname,
                http_path=self._settings.databricks_http_path,
                access_token=self._settings.databricks_token,
            )
            yield conn
        except DatabricksConnectionError:
            raise
        except Exception as exc:
            logger.error(
                "Databricks SQL connection error",
                extra={"data_mode": "live"},
            )
            raise DatabricksConnectionError(sanitize_error(exc)) from exc
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def execute_read_only(
        self,
        query: str,
        params: Optional[Dict[str, Any]] = None,
        cache_key: Optional[str] = None,
        use_cache: bool = True,
    ) -> List[Dict[str, Any]]:
        assert_read_only_sql(query)
        if use_cache and cache_key:
            cached = self._cache.get(cache_key)
            if cached is not None:
                return cached

        with self._connection() as conn:
            cursor = conn.cursor()
            try:
                if params:
                    cursor.execute(query, parameters=params)
                else:
                    cursor.execute(query)
                columns = [desc[0] for desc in (cursor.description or [])]
                rows = cursor.fetchall()
                result = [
                    {columns[i]: _normalize_value(row[i]) for i in range(len(columns))}
                    for row in rows
                ]
            finally:
                try:
                    cursor.close()
                except Exception:
                    pass

        if use_cache and cache_key:
            self._cache.set(cache_key, result)
        return result

    def test_select_1(self) -> Tuple[bool, Optional[str]]:
        """Execute a lightweight SELECT 1 connectivity check."""
        try:
            rows = self.execute_read_only("SELECT 1 AS ok", cache_key="health:select_1", use_cache=True)
            ok = bool(rows) and list(rows[0].values())[0] == 1
            return ok, None
        except Exception as exc:
            return False, sanitize_error(exc)

    def inspect_table_columns(self, schema: str, table: str) -> Optional[List[str]]:
        """Inspect actual Unity Catalog table columns via DESCRIBE TABLE. Returns None if missing."""
        key = f"{schema}.{table}"
        if key in self._schema_cache:
            return self._schema_cache[key]
        cache_key = f"schema:{self.catalog}:{key}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            self._schema_cache[key] = cached
            return cached

        table_ref = self.full_table_name(schema, table)
        try:
            rows = self.execute_read_only(
                f"DESCRIBE TABLE {table_ref}",
                cache_key=f"describe:{self.catalog}:{key}",
                use_cache=True,
            )
            cols: List[str] = []
            for row in rows:
                col_name = str(row.get("col_name") or "").strip()
                if not col_name or col_name.startswith("#"):
                    break
                cols.append(col_name)
            self._schema_cache[key] = cols
            self._cache.set(cache_key, cols)
            return cols
        except Exception as exc:
            logger.warning(
                "Table schema inspection failed: %s",
                sanitize_error(exc),
                extra={"data_mode": "live", "table": key},
            )
            return None

    def fetch_table_rows(
        self,
        schema: str,
        table: str,
        filters: Optional[Dict[str, Tuple[str, Any]]] = None,
        limit: int = 5000,
    ) -> Tuple[List[Dict[str, Any]], List[str], Optional[str]]:
        """
        Read rows from a Unity Catalog table with parameterized equality filters.
        Returns (rows, columns, error_message).
        """
        columns = self.inspect_table_columns(schema, table)
        if columns is None:
            return [], [], f"Table {self.display_table_name(schema, table)} is unavailable or inaccessible."

        safe_limit = max(1, min(int(limit), 50000))
        table_ref = self.full_table_name(schema, table)
        where_clauses: List[str] = []
        params: Dict[str, Any] = {}

        if filters:
            col_lookup = {c.lower(): c for c in columns}
            for param_name, (col_name, value) in filters.items():
                if value is None:
                    continue
                if col_name.lower() in col_lookup and _SAFE_IDENTIFIER.match(param_name):
                    actual_col = col_lookup[col_name.lower()]
                    where_clauses.append(f"`{actual_col}` = %({param_name})s")
                    params[param_name] = value

        query = f"SELECT * FROM {table_ref}"
        if where_clauses:
            query += " WHERE " + " AND ".join(where_clauses)
        query += f" LIMIT {safe_limit}"

        cache_sig = "|".join(f"{k}={v}" for k, v in sorted(params.items()))
        cache_key = f"rows:{self.catalog}:{schema}.{table}:{safe_limit}:{cache_sig}"
        try:
            rows = self.execute_read_only(query, params=params or None, cache_key=cache_key)
            return rows, columns, None
        except Exception as exc:
            err = sanitize_error(exc)
            logger.warning(
                "Table query failed: %s",
                err,
                extra={"data_mode": "live", "table": f"{schema}.{table}"},
            )
            return [], columns, err

    def fetch_table_count(self, schema: str, table: str) -> Tuple[Optional[int], Optional[str]]:
        columns = self.inspect_table_columns(schema, table)
        if columns is None:
            return None, f"Table {self.display_table_name(schema, table)} not found or inaccessible."
        table_ref = self.full_table_name(schema, table)
        cache_key = f"count:{self.catalog}:{schema}.{table}"
        try:
            rows = self.execute_read_only(
                f"SELECT COUNT(*) AS row_count FROM {table_ref}",
                cache_key=cache_key,
            )
            if not rows:
                return None, "COUNT query returned no rows."
            val = rows[0].get("row_count")
            return int(val) if val is not None else None, None
        except Exception as exc:
            return None, sanitize_error(exc)


def _normalize_value(value: Any) -> Any:
    """Convert Databricks/Decimal/datetime values into JSON-safe primitives."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if hasattr(value, "isoformat"):
        return value.isoformat()
    try:
        from decimal import Decimal

        if isinstance(value, Decimal):
            return float(value)
    except Exception:
        pass
    return str(value)
