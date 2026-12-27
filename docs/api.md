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

## Prototype estimates and execution evidence

`/api/forecasts` adds `uncertainty` with chronological calibration/evaluation metadata and separate `estimated_lower_bound`/`estimated_upper_bound` fields on forecast rows. These do not replace source bounds. `recursive_validation` contains the captured read-only seven-horizon backtest result, its run ID and capture time. Backtest scope covers all series even when the forecast view is filtered. Successful run execution can have `gates_passed=false` when statistical coverage fails.

`/api/inventory` adds `planning`, including explicit assumptions, estimated warehouse demand and gross cover, suggested buffers/reorder points, and supplier candidates. Reservations and source safety thresholds remain null when absent. Allocation uses all relevant warehouses before applying the warehouse filter.

`/api/monitoring` includes `workflow_evidence` and `governance` from separately captured management metadata. Promotion verification correlates registry aliases, model versions, MLflow validation metrics, and matching successful workflow task IDs. Historical monitoring values remain baseline observations.

`/api/rollback` can report `Verified historical notebook execution` when saved execution output, restored-version readback, and the audit event's fields/timing agree. `current_alias_version` is a later registry observation, with its own `registry_checked_at`. See [the evidence and planning methods](prototype-planning.md).
