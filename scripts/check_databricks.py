"""
Standalone read-only Azure Databricks connectivity & Unity Catalog schema inspector.

Usage:
    backend/.venv/bin/python scripts/check_databricks.py
"""
from __future__ import annotations

import json
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.cache import TTLCache  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import EXPECTED_TABLES, DatabricksClient  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-cloud", action="store_true", help="Confirm approval of read-only SQL compute costs")
    args = parser.parse_args()
    if not args.allow_cloud:
        parser.error("SQL checks require approved compute costs. Pass --allow-cloud after approval.")
    settings = get_settings()
    print("=== PharmaShield AI Databricks Connectivity Check ===")
    print(json.dumps(settings.safe_summary(), indent=2))

    if not settings.databricks_credentials_present:
        print("\n[INFO] Credentials missing or contain placeholders.")
        print("Missing env vars:", ", ".join(settings.missing_env_vars))
        print("Copy .env.example to .env and populate all three DATABRICKS_* values.")
        return 2

    client = DatabricksClient(settings, TTLCache(ttl_seconds=30))
    ok, err = client.test_select_1()
    print(f"\nSELECT 1 test: {'PASS' if ok else 'FAIL'}")
    if err:
        print("Error:", err)
        return 1

    print(f"\nInspecting Unity Catalog '{settings.databricks_catalog}' tables:")
    for schema, table in EXPECTED_TABLES:
        cols = client.inspect_table_columns(schema, table)
        full = client.display_table_name(schema, table)
        if cols is None:
            print(f"  [MISSING/INACCESSIBLE] {full}")
        else:
            cnt, c_err = client.fetch_table_count(schema, table)
            cnt_label = str(cnt) if cnt is not None else f"err ({c_err})"
            print(f"  [OK] {full} | rows={cnt_label} | cols={', '.join(cols)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
