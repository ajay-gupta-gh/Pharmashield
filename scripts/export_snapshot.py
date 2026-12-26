"""Export existing Databricks tables once after explicit approval of SQL costs."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.cache import TTLCache
from app.config import get_settings
from app.db import EXPECTED_TABLES, DatabricksClient


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-cloud", action="store_true", help="Confirm approval of read-only SQL compute costs")
    args = parser.parse_args()
    if not args.allow_cloud:
        parser.error("Export requires approved cloud SQL costs. Pass --allow-cloud after approval.")
    settings = get_settings()
    client = DatabricksClient(settings, TTLCache(ttl_seconds=0))
    tables = {}
    for schema, table in EXPECTED_TABLES:
        columns = client.inspect_table_columns(schema, table)
        if columns is None:
            raise RuntimeError(f"Cannot export {schema}.{table}. Previous snapshot is preserved.")
        rows = client.execute_read_only(f"SELECT * FROM {client.full_table_name(schema, table)}", use_cache=False)
        tables[client.display_table_name(schema, table)] = {
            "columns": columns, "row_count": len(rows), "rows": rows,
        }
        print(f"Exported {schema}.{table}: {len(rows)} rows", flush=True)
    sales = tables[f"{settings.databricks_catalog}.silver.sales"]["rows"]
    dates = [str(row["sales_date"])[:10] for row in sales if row.get("sales_date")]
    bundle = {
        "format_version": 1,
        "source": "databricks",
        "catalog": settings.databricks_catalog,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "reference_date": max(dates) if dates else None,
        "tables": tables,
    }
    destination = settings.snapshot_file
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent, delete=False) as output:
            temporary_path = Path(output.name)
            json.dump(bundle, output, allow_nan=False)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary_path, destination)
    finally:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink()
    print("Local Databricks snapshot saved. Restart the app in auto or snapshot mode.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
