# PharmaShield AI

**Risk-Aware Pharmaceutical Supply Chain Intelligence & Autonomous MLOps Control Center**

PharmaShield AI connects a read-only **FastAPI** backend and a **React + TypeScript + Apache ECharts** dashboard to an existing **Azure Databricks Unity Catalog (`pharmashield`)** Medallion architecture and MLflow model registry (`pharmashield.ml.demand_forecast`).

> **Important Governance Notice:**
> - All recommendations (shortage alerts, inventory redistribution, expiry review, supplier risk, retraining triggers) are **advisory only** and require human approval.
> - This application performs **read-only SQL queries only**. It does **not** execute procurement, inventory transfers, notebook runs, or MLflow alias modifications.
> - When Databricks credentials are not configured in `.env`, the backend runs in **explicitly labelled Offline Demo Mode** using synthetic prototype data (`2025-12-31` historical simulation reference date). Mock data is never represented as live Databricks results.

---

## Quick Start (Local Demo)

### 1. Configure Environment (Optional for Offline Demo, Required for Live Databricks)

```bash
cp .env.example .env
```

Edit `.env` with your read-only Azure Databricks SQL Warehouse credentials:

```env
DATABRICKS_SERVER_HOSTNAME=adb-7405608494492851.11.azuredatabricks.net
DATABRICKS_HTTP_PATH=/sql/1.0/warehouses/<YOUR_WAREHOUSE_ID>
DATABRICKS_TOKEN=<YOUR_PERSONAL_ACCESS_TOKEN>
DATABRICKS_CATALOG=pharmashield
PHARMASHIELD_DATA_MODE=auto
```

### 2. Verify Dependencies

```bash
# Backend virtualenv
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt

# Frontend packages
npm --prefix frontend install
```

### 3. Choose a data mode

`PHARMASHIELD_DATA_MODE=auto` uses a local Databricks snapshot when one exists and otherwise uses generated synthetic demo data. This default runs locally even when credentials are configured.

For a local export, set `PHARMASHIELD_SNAPSHOT_PATH=snapshots/pharmashield.json`. The dashboard labels this mode **LOCAL DATABRICKS SNAPSHOT** and displays the export time and historical reference date. An explicitly selected snapshot with an invalid file reports unavailable data.

After approving SQL compute costs and manually starting the existing warehouse, create a snapshot once with

```bash
npm run export:snapshot -- --allow-cloud
```

The exporter reads all 14 existing tables and atomically saves their schemas, complete rows, counts, catalog, export timestamp, and historical reference date. A failed export preserves the previous file. Snapshot files are excluded from Git. Run `npm run capture:metadata` afterward to attach workflow and registry evidence through read-only management APIs, then restart the backend. Metadata capture does not run SQL or start compute.

To demonstrate live queries, set `PHARMASHIELD_DATA_MODE=live` after approving compute costs and manually starting the warehouse. Verify connectivity with

```bash
npm run check:databricks -- --allow-cloud
```

The connector checks warehouse state before opening SQL sessions and refuses a stopped warehouse. Keep the warehouse stopped during ordinary local development. The UI performs no timed health polling. The state check and a warehouse transition can race, so manually stop compute after an approved live session.

### 4. Launch Both Backend & Frontend (One Command)

```bash
npm start
```

| Service | URL |
| --- | --- |
| **Frontend Dashboard** | http://localhost:4175 |
| **Backend REST API** | http://localhost:8000 |
| **Swagger / OpenAPI Docs** | http://localhost:8000/docs |

---

## Running Tests & Builds

```bash
# Backend unit, integration, security & missing-data tests
npm run test:backend

# Frontend TypeScript check & production build
npm run test:frontend
```

---

## Existing Azure Databricks Assets (Preserved)

- **Workspace:** `WorkspaceAjay` (`adb-7405608494492851.11.azuredatabricks.net`)
- **Unity Catalog:** `pharmashield` (`bronze`, `silver`, `gold`, `quarantine`, `ml`)
- **Lakeflow Job:** `PharmaShield_AI_Demo_Workflow`
- **Registered Model:** `pharmashield.ml.demand_forecast` (XGBoost, Baseline Version 1)
- **Notebooks:** `01_data_generation` through `10_model_rollback` (not rebuilt or modified)
- **Prototype Scale:** 20 synthetic SKUs (`MED-001`–`MED-020`), 3 regions (`Bengaluru`, `Mumbai`, `Hyderabad`), 6 warehouses, 5 suppliers (`SUP-001`–`SUP-005`), 365 days history, 7-day demand forecasts.

---

## Documentation

- [Disease-aware Demand research page](docs/disease-aware-demand.md) — official outbreak records, public generic names, isolated synthetic-sales experiments and validation limits.
- [PharmaShield Assistant](docs/assistant.md) — local data guide, supported questions, evidence, privacy and configuration. No AI API is required in the default local mode.
- [Start here: Teammate Onboarding and Operating Guide](docs/teammate-guide.md) — every page, data sources, snapshot extraction, thresholds, MLOps, rollback, real-world transition, and CI/CD.
- [Architecture Documentation](docs/architecture.md)
- [REST API Reference](docs/api.md)
- [Live Demo Walkthrough](docs/demo-walkthrough.md)
- [Environment Template](.env.example)

---

## Implementation Scope & Future Phases

**Implemented (Phase 1):**
- Read-only FastAPI backend with Databricks SQL Connector, schema inspection, parameterized SQL, TTL caching, structured JSON logging with secret redaction, and explicit offline demo mode.
- 10-page React/TypeScript/Tailwind/shadcn-style/Apache ECharts control center with light & dark mode.
- Transparent rule-based risk engine (cumulative shortage deduplication, expiry buckets, supplier reliability rules, demand surge +25% rule, model degradation monitoring, source-reported rollback status and independent verification fields).

**Planned / Future Phases (Not Yet Implemented):**
- External CDSCO / IDSP data ingestion.
- Real regulatory qualification & audit evidence integration.
- Document-search RAG and autonomous supply-chain copilot workflows (the local data guide is implemented).
- Advanced autonomous recovery workflows with formal approval gates.

## Handoff alignment

The demo monitoring threshold is 12% absolute WAPE. Monitoring decisions are shown only when the export contains a decision; health flags alone do not prove retraining execution. Captured registry, MLflow validation gates, and matching successful workflow task IDs verify demo promotion separately from baseline monitoring. A historical rollback still requires event-linked execution and model-state evidence; a source `SUCCESS` or a later alias observation alone is insufficient.

The Inventory Management page includes a **Prototype planning** tab with labelled demand allocation, one-day safety buffers, gross cover, reorder points, and supplier candidates. Demand Forecasting includes separately labelled historical error bands with a chronological calibration/evaluation report. Source fields remain unchanged. See [prototype assumptions, validation limits, and refresh instructions](docs/prototype-planning.md).

Azure DevOps CI/CD uses [azure-pipelines.yml](azure-pipelines.yml) with separate code-only CI and protected snapshot delivery to the existing free App Service. See [the Azure DevOps setup and operating guide](docs/azure-devops.md).

Supplier totals count unique supplier IDs. Qualification requires all exported records for a supplier to carry a qualifying flag. Operational risk uses the highest observed severity for the supplier when counting high-risk suppliers. Predictions use the existing `quantity` column as actual demand. Warehouse details use the Silver inventory table, with Gold regional aggregates available as a fallback.

External surveillance and regulatory feeds, document-search RAG, advanced supplier disruption prediction, Digital Twin simulation, multi-agent AI, federated learning, and autonomous FinOps remain future scope. Cold Chain IoT is excluded. The floating local assistant explains existing data and documented rules; it does not perform autonomous actions.
