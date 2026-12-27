# Hosted dashboard audit

Checked on 2026-12-27 at https://pharmashield-ajay-bc01b4.azurewebsites.net.

## Results

- All 10 pages passed Chromium checks at 1440 × 1000 and 390 × 844. No browser console errors, page errors, or document overflow were recorded. Existing tables can scroll horizontally within their cards.
- All 14 authenticated API endpoints returned HTTP 200 in snapshot mode.
- Medicine, region, warehouse, and historical date filters, reset, empty results, invalid date recovery, temporary API failure recovery, dark mode, and mobile navigation passed interaction checks.
- Backend regression suite passed 85 tests after the prototype estimates, recursive backtest, and historical execution evidence updates. Frontend build and TypeScript checks passed.
- Unauthenticated dashboard, assets, API, and documentation requests returned HTTP 401. The public health check remained available. Environment files, unknown API routes, and missing assets returned HTTP 404 after authentication.
- Azure hosting remained F1 Free. AjaySQLWH was STOPPED when checked through its management API. The initial website audit used no SQL compute or training. After separate user approval, one read-only Standard-mode serverless backtest completed successfully in 5 minutes 35 seconds, with zero automatic retries and a 600-second timeout. Its coverage gates failed, and those results are displayed. This approved run consumes student credits. It did not modify existing tables, models, aliases, or notebooks.

The browser checks used Chromium. Safari was not directly automated.

## Corrections deployed

| Area | Result |
| --- | --- |
| Demand forecasting | Seven point forecasts display without repeated empty interval cells. Partial source bounds cannot become a complete aggregate interval. Invalid date ranges preserve controls and reset. API validation rejects impossible calendar dates. |
| Inventory | All 120 inventory positions display. Missing safety thresholds no longer produce a misleading zero low-cover count. Optional planning columns appear when source values exist. |
| Expiry | Batch joins recover warehouses and derive days remaining from the historical reference date. Two batches are Critical, with 10 and 15 days remaining at 2025-12-31. |
| Suppliers | Five unique supplier scorecards replace 40 supplier–medicine rows. Lead time and on-time rate are averaged; risk reflects the highest source-record risk. Qualification labels are normalized. |
| MLOps | Missing monitoring MAE/RMSE are no longer plotted as zero. Baseline validation WAPE is distinguished from stress monitoring. Saved metadata shows the nine successful tasks from existing workflow run 997682855000617. |
| DataOps and layout | An empty quarantine result is labelled clearly. Cards stay within desktop and mobile page widths. Entirely empty optional columns are omitted with context where needed. |

## Remaining source requirements

| Output | Evidence needed |
| --- | --- |
| Validated recursive forecast bounds | Prototype historical error bands are now available. Aggregate held-out coverage is 75% against a 90% target and is flagged. Recursive-horizon coverage remains unverified. |
| Operational inventory planning inputs | The Prototype planning tab provides labelled estimates for 120 positions and 23 replenishment reviews. Actual reservations, thresholds, and supplier contracts still need source records. |
| Historical governance evidence | Demo promotion to version 3 has matched registry, MLflow, and successful workflow evidence. The earlier rollback is now verified using saved notebook alias readback, execution timing, and the matching audit event. Later alias state remains separately labelled. |

The hosted app uses the saved export of synthetic Databricks prototype tables, with simulation reference date 2025-12-31. Workflow metadata has a separate capture timestamp. Neither dataset refreshes automatically. Recommendations remain advisory.

No manual intervention is required to use the deployed fixes. The remaining outputs require upstream data or verification evidence before they can be presented as available.
