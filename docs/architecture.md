# PharmaShield AI — System Architecture

## Overview

PharmaShield AI follows a clean read-only separation between the existing Azure Databricks Medallion/MLOps platform and the local demonstration web application:

```
Existing Azure Databricks (WorkspaceAjay)
├── Unity Catalog: pharmashield
│   ├── bronze.sales
│   ├── quarantine.sales
│   ├── silver.{sales, inventory, suppliers}
│   ├── gold.{inventory_summary, forecasting_features, model_predictions,
│   │         demand_forecasts, shortage_risk, inventory_transfers,
│   │         expiry_risk, model_monitoring, rollback_events}
│   └── ml.demand_forecast (XGBoost Version 1 Baseline)
└── Lakeflow Job: PharmaShield_AI_Demo_Workflow (Notebooks 01–10)
             │
             ▼  (Read-only Databricks SQL Connector + parameterized queries + DESCRIBE TABLE)
FastAPI Backend (http://localhost:8000)
├── config.py        → Secret-safe environment loading & auto/live/snapshot/demo resolution
├── logging_config.py→ Structured JSON logs with PAT/Bearer redaction filter
├── cache.py         → Thread-safe TTL query cache (default 60s)
├── db.py            → Read-only SQL guardrail (rejects mutations / multi-statement SQL)
├── column_mapper.py → Flexible alias mapping after inspecting live Delta schemas
├── risk_engine.py   → Transparent rule-based risk & surge logic
└── routers/api.py   → 14 GET endpoints (12 core + /filters + /architecture)
             │
             ▼  (JSON over HTTP, CORS restricted to localhost dev origins)
React + TypeScript + Vite Frontend (http://localhost:4175)
├── TanStack Query   → Caching, loading skeletons, retry & error states
├── Apache ECharts   → Interactive SVG charts (light & dark mode aware)
└── 10 Control Center Pages (Executive Overview → System Architecture)
```

## Key Engineering Guardrails

1. **No Credential Leakage:** `DATABRICKS_TOKEN` lives strictly server-side, is excluded from `repr()`, API summaries, and logs via `SecretRedactionFilter`, and `.env` is ignored by Git.
2. **Strict Read-Only Access:** `assert_read_only_sql()` rejects any statement that isn't `SELECT`, `WITH`, `DESCRIBE`, `SHOW`, or `EXPLAIN`, rejects multi-statement queries, and rejects mutating keywords.
3. **Honest Provenance:** Every API payload contains a `provenance` object (`mode`, `is_live`, `is_synthetic_data`, `reference_date`, `tables_queried`, `missing_tables`, `advisory_only`). Missing/inaccessible live tables return `null` (`"Unavailable"` in UI), never fabricated zeros.
4. **No Cumulative Double-Counting:** Shortage KPI totals deduplicate cumulative horizon values by taking the peak shortage per unique `(medicine_id, region)` pair rather than blindly summing across all 7 days.
5. **Verified Rollbacks Only:** Source-reported rollback status is displayed with verification pending. Verified status requires both execution and deployed model state evidence.

## Snapshot execution

An approved one-time exporter reads existing tables through the SQL connector and writes a local JSON bundle. `SnapshotClient` implements table schema inspection, filtered rows, and counts against this bundle. The existing data service computes the same dashboard responses from those tables. Auto mode selects a local snapshot when available and otherwise uses generated demo data. Live mode requires explicit selection and a running warehouse. Snapshot mode uses local disk access only.
