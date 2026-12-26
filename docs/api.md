# PharmaShield AI — REST API Reference

Base URL: `http://localhost:8000`  
Interactive Swagger UI: `http://localhost:8000/docs`  
OpenAPI Schema: `http://localhost:8000/openapi.json`

All endpoints are **read-only (`GET`)** and include response headers:
- `X-Request-ID`: correlation ID for structured logs
- `X-PharmaShield-Mode`: `live`, `snapshot`, or `demo`

Every domain response includes a `provenance` envelope distinguishing live Azure Databricks results from explicitly labelled offline synthetic demo data.

| Endpoint | Query Params | Description |
| --- | --- | --- |
| `GET /api/health` | — | Backend status, mode (`live`/`snapshot`/`demo`), `SELECT 1` connectivity check, cache stats, and setup instructions if unconfigured |
| `GET /api/filters` | — | Dynamic dropdown options (`medicines`, `regions`, `warehouses`, `suppliers`, date ranges) |
| `GET /api/overview` | `medicine`, `region` | Executive KPIs, regional risk breakdown, demand snapshot, model health, advisory alerts |
| `GET /api/forecasts` | `medicine`, `region`, `date_from`, `date_to` | Historical demand vs 7-day forecasts and demand surge detection (`>= +25%`) |
| `GET /api/shortages` | `medicine`, `region`, `date_from`, `date_to` | Shortage ledger, severity breakdown, and deduplicated peak shortage KPIs |
| `GET /api/inventory` | `medicine`, `region`, `warehouse` | Warehouse and regional inventory distribution with low-cover tracking |
| `GET /api/transfers` | `medicine`, `region` | Advisory inter-regional redistribution proposals (`Pending Approval`) and flow matrix |
| `GET /api/expiry` | `medicine`, `region` | Batch-level expiry risk watchlist and horizon buckets (`0-30`, `31-60`, `61-90`, `90+` days) |
| `GET /api/suppliers` | `region` | Supplier lead time, on-time delivery rate, prototype qualification flag, and rule-based risk scorecards |
| `GET /api/monitoring` | — | Model drift monitoring series, normal vs simulated surge comparison, and retraining decisions |
| `GET /api/model-performance` | `medicine`, `region` | Actual vs predicted validation series and computed MAE, RMSE, and WAPE metrics |
| `GET /api/data-quality` | — | Bronze, Quarantine, Silver, and Gold counts, pass rate, 14-table accessibility statuses, and quarantine reasons |
| `GET /api/rollback` | — | Rollback event history with strict verification status (`Verified` vs `Unverified`) |
| `GET /api/architecture` | — | Existing Azure Databricks workspace, notebook (`01`–`10`), table, and roadmap metadata |

## Input Validation

- `medicine`, `region`, `warehouse`: validated against `^[A-Za-z0-9_\- ]{1,64}$` (HTTP `422` on invalid input).
- `date_from`, `date_to`: strict ISO `YYYY-MM-DD` format, with `date_from <= date_to`.

## Local snapshots

Snapshot responses include `mode=snapshot`, `is_live=false`, `source_label`, `exported_at`, and the historical `reference_date` in provenance. Health includes `snapshot_loaded` and `snapshot_exported_at`. Missing or invalid snapshots produce degraded health and unavailable domain values. All snapshot reads remain local.
