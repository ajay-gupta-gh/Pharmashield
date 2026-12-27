from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from app.config import Settings
from app.db import validate_table_ref


class SnapshotClient:
    """Read exported table rows locally using the same interface as the SQL client."""

    def __init__(self, settings: Settings) -> None:
        self.catalog = settings.databricks_catalog
        self.tables: Dict[str, Any] = {}
        self.exported_at: Optional[str] = None
        self.reference_date: Optional[str] = None
        self.workflow_evidence: Dict[str, Any] = {}
        self.registry_evidence: Dict[str, Any] = {}
        self.recursive_validation: Dict[str, Any] = {}
        self.rollback_evidence: List[Dict[str, Any]] = []
        self.error: Optional[str] = None
        try:
            with settings.snapshot_file.open(encoding="utf-8") as source:
                bundle = json.load(source)
            if bundle.get("format_version") != 1 or bundle.get("source") != "databricks":
                raise ValueError("Unsupported snapshot format or source")
            if bundle.get("catalog") != self.catalog:
                raise ValueError("Snapshot catalog differs from DATABRICKS_CATALOG")
            exported_at = bundle["exported_at"]
            if datetime.fromisoformat(exported_at.replace("Z", "+00:00")).tzinfo is None:
                raise ValueError("Snapshot export time must include a timezone")
            reference_date = bundle.get("reference_date")
            if reference_date:
                date.fromisoformat(reference_date)
            tables = bundle["tables"]
            if not isinstance(tables, dict) or not tables:
                raise ValueError("Snapshot has no table exports")
            for name, table in tables.items():
                parts = name.split(".")
                if len(parts) != 3 or parts[0] != self.catalog:
                    raise ValueError("Snapshot contains an invalid table reference")
                validate_table_ref(*parts)
                columns, rows = table["columns"], table["rows"]
                if not isinstance(columns, list) or not columns or not all(isinstance(c, str) for c in columns):
                    raise ValueError("Snapshot columns must be a nonempty list of names")
                if not isinstance(rows, list) or table["row_count"] != len(rows):
                    raise ValueError("Snapshot row count differs from exported rows")
                if not all(isinstance(row, dict) and set(row) == set(columns) for row in rows):
                    raise ValueError("Snapshot rows differ from the exported columns")
            self.tables = tables
            self.exported_at = exported_at
            self.reference_date = reference_date
            evidence = bundle.get("workflow_evidence", {})
            self.workflow_evidence = evidence if isinstance(evidence, dict) else {}
            registry = bundle.get("registry_evidence", {})
            self.registry_evidence = registry if isinstance(registry, dict) else {}
            validation = bundle.get("recursive_validation", {})
            self.recursive_validation = validation if isinstance(validation, dict) else {}
            rollback = bundle.get("rollback_evidence", [])
            self.rollback_evidence = rollback if isinstance(rollback, list) else []
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.error = "Snapshot unavailable or invalid. Configure PHARMASHIELD_SNAPSHOT_PATH with a valid Databricks export."

    def display_table_name(self, schema: str, table: str) -> str:
        validate_table_ref(self.catalog, schema, table)
        return f"{self.catalog}.{schema}.{table}"

    def inspect_table_columns(self, schema: str, table: str) -> Optional[List[str]]:
        exported = self.tables.get(self.display_table_name(schema, table))
        return list(exported["columns"]) if exported is not None else None

    def fetch_table_rows(
        self,
        schema: str,
        table: str,
        filters: Optional[Dict[str, Tuple[str, Any]]] = None,
        limit: int = 5000,
    ) -> Tuple[List[Dict[str, Any]], List[str], Optional[str]]:
        name = self.display_table_name(schema, table)
        exported = self.tables.get(name)
        if exported is None:
            return [], [], self.error or f"Table {name} is missing from the local snapshot."
        rows = exported["rows"]
        for column, value in (filters or {}).values():
            if value is not None and column in exported["columns"]:
                rows = [row for row in rows if row.get(column) == value]
        return [dict(row) for row in rows[:max(1, limit)]], list(exported["columns"]), None

    def fetch_table_count(self, schema: str, table: str) -> Tuple[Optional[int], Optional[str]]:
        name = self.display_table_name(schema, table)
        exported = self.tables.get(name)
        if exported is None:
            return None, self.error or f"Table {name} is missing from the local snapshot."
        return exported["row_count"], None
