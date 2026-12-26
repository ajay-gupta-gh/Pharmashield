# PharmaShield AI — Live Project Demonstration Walkthrough

## Before You Present

1. If presenting with **live Azure Databricks**, approve compute costs first and set `PHARMASHIELD_DATA_MODE=live`.
   - Ensure `.env` has valid `DATABRICKS_SERVER_HOSTNAME`, `DATABRICKS_HTTP_PATH`, and `DATABRICKS_TOKEN`.
   - Start your SQL Warehouse in `WorkspaceAjay` and run `npm run check:databricks -- --allow-cloud` to verify `SELECT 1` passes and all 14 tables are readable.
2. For a snapshot presentation, use `PHARMASHIELD_DATA_MODE=snapshot` with the exported file and identify the displayed export timestamp. For **Offline Demo Mode**:
   - Keep `.env` unconfigured (or set `PHARMASHIELD_DATA_MODE=demo`) and explicitly state upfront that the dashboard is showing synthetic offline demo data referenced to `2025-12-31`.
3. Start both backend and frontend with:
   ```bash
   npm start
   ```
   Open `http://localhost:4175` and keep `http://localhost:8000/docs` in a second tab.

## Suggested 8-Minute Demo Flow

1. **Executive Overview (`/`)** — Highlight the mode indicator badge (`LIVE DATABRICKS` vs `OFFLINE DEMO`), the historical simulation reference date, the 5 core KPI cards, demand pulse chart, regional risk comparison, and advisory alerts.
2. **Demand Forecasting (`/forecasting`)** — Select an available medicine from the filter and `Bengaluru` to show the historical vs 7-day forecast curve and any observed demand surge alert. Point out that forecasts start after the historical simulation reference date (not today).
3. **Shortage Intelligence (`/shortages`)** — Explain the **cumulative shortage deduplication** methodology note so stakeholders see KPIs never double-count across the 7-day horizon.
4. **Inventory Management (`/inventory`)** — Walk through warehouse stock distribution across the 6 warehouses in Bengaluru, Mumbai, and Hyderabad.
5. **Inventory Redistribution (`/transfers`)** — Show the inter-regional transfer corridors and emphasize the **Advisory Only / Pending Approval** governance banner.
6. **Expiry Intelligence (`/expiry`)** — Review the `0-30`, `31-60`, `61-90`, and `90+` day buckets and batch-level watchlist sorted soonest-first.
7. **Supplier Intelligence (`/suppliers`)** — Walk through the Lead Time vs OTD scatter plot and transparent rule-based risk rules (`SUP-R1`, `SUP-R2`, `SUP-R3`). Explicitly note qualification statuses are prototype metadata, not regulatory audit evidence.
8. **DataOps Control Center (`/dataops`)** — Show Bronze → Quarantine → Silver → Gold volumes, validation pass rate, quarantine rejection reasons, and the 14-table Unity Catalog status ledger.
9. **MLOps Control Center (`/mlops`)** — Compare actual vs predicted demand, MAE/RMSE/WAPE across normal vs simulated surge scenarios, conditional retraining decisions, and source-reported rollback status and any independent verification evidence.
10. **System Architecture (`/architecture`)** — Conclude with the end-to-end architecture preserving existing notebooks `01`–`10`, `PharmaShield_AI_Demo_Workflow`, and the clearly marked future implementation phases (CDSCO/IDSP, regulatory evidence, GenAI Copilot, autonomous recovery).
