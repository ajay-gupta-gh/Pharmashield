# PharmaShield AI: teammate onboarding and operating guide

**Audience:** teammates joining development, data engineering, supply-chain analytics, or MLOps.  
**Prepared:** 29 December 2026, from the repository, saved Databricks export, captured notebook source, and recorded deployment evidence.  
**How to read this guide:** start with sections 1–4, tour the application in section 5, then read the technical and operating sections relevant to your role.

This guide describes the implementation that exists. Example calculations are labelled as examples. Recorded cloud results are historical observations, not a fresh cloud inspection on the date of this document. No warehouse or training job was started to prepare this guide.

The new floating **Ask PharmaShield** panel is a local data guide. It explains supplier risk, potential regional surplus, shortage summaries and project rules without an external AI API. See [assistant usage, logic and limits](assistant.md). This local addition requires deployment before it appears on the hosted website.

## Contents

1. [What the project is](#1-what-the-project-is)
2. [The three systems a teammate needs to distinguish](#2-the-three-systems-a-teammate-needs-to-distinguish)
3. [What data we use](#3-what-data-we-use)
4. [How a website request works](#4-how-a-website-request-works)
5. [Every application page explained](#5-every-application-page-explained)
6. [Rules and thresholds](#6-rules-and-thresholds)
7. [How the forecasting model works](#7-how-the-forecasting-model-works)
8. [How MLOps works](#8-how-mlops-works)
9. [Model rollback: when, why, and how](#9-model-rollback-when-why-and-how)
10. [How the Databricks snapshot is extracted](#10-how-the-databricks-snapshot-is-extracted)
11. [Deployment and authentication](#11-deployment-and-authentication)
12. [What CI/CD does](#12-what-cicd-does)
13. [Application rollback and data recovery](#13-application-rollback-and-data-recovery)
14. [The Azure DevOps dashboard](#14-the-azure-devops-dashboard)
15. [What changes with real-world data](#15-what-changes-with-real-world-data)
16. [Joining the team and running locally](#16-joining-the-team-and-running-locally)
17. [Troubleshooting and common questions](#17-troubleshooting-and-common-questions)
18. [Repository map and ownership](#18-repository-map-and-ownership)
19. [A first-day walkthrough](#19-a-first-day-walkthrough)
20. [Glossary](#20-glossary)

## 1. What the project is

PharmaShield AI is an advisory pharmaceutical supply-chain control center. It brings together demand forecasts, stock balances, shortage risks, redistribution proposals, expiry risks, supplier indicators, data-quality results, and model-governance evidence.

It helps a team answer questions such as:

- How much demand is forecast for the next seven days of the dataset?
- Which medicine–region combinations may run short, even if total network stock looks sufficient?
- Could stock in another region help cover a deficit?
- Which batches need expiry review?
- Which suppliers have concerning delivery indicators?
- Did model performance deteriorate under a demand surge?
- Is there evidence that retraining, promotion, or rollback actually happened?

The website is **read-only**. It does not place orders, reserve stock, approve or execute transfers, launch the existing Databricks notebooks, train models, or change MLflow aliases. A recommendation on a page is information for a person to review.

The project has real engineering integrations—Databricks, MLflow, an Azure-hosted application, and Azure DevOps—but the current supply-chain records are **synthetic prototype data**. “Exported from Databricks” describes where the records were read, not whether they came from a real pharmacy or manufacturer.

Some project titles use “autonomous MLOps.” The implemented website is an observation and evidence layer. Conditional training and alias changes belong to the separate Databricks demo workflow when that workflow is deliberately executed.

## 2. The three systems a teammate needs to distinguish

| System | Its job | What it changes |
| --- | --- | --- |
| Azure Databricks and MLflow | Generate/validate prototype data, prepare features, train and evaluate models, produce forecasts and risk tables, record model events | Upstream Delta tables, model versions, and aliases when the relevant notebooks/jobs run |
| PharmaShield application | Read saved or live table results, calculate dashboard summaries and labelled estimates, display evidence | Browser state and local calculations; no upstream business or model mutations |
| Azure DevOps | Test and package application code; deliver an approved release; display engineering widgets | The hosted application release after an explicit production run and approval |

There are therefore **three separate release concerns**: application code, data snapshot, and model version. Changing one does not automatically update the other two.

### End-to-end picture

```mermaid
flowchart TD
    A[Synthetic prototype inputs / future approved source systems]
    A --> B[Databricks: Bronze, validation, Silver]
    B --> C[Gold features and MLflow training/evaluation]
    C --> D[Stored forecasts, shortages, transfers, expiry and monitoring]
    B --> E[Approved one-time SQL export]
    D --> E
    E --> F[Local JSON snapshot]
    G[Read-only workflow, registry and saved-notebook metadata capture] --> F
    F --> H[Compressed Azure DevOps Secure File]
    I[GitHub application code] --> J[Azure Pipelines: tests and code artifact]
    H --> K[Approved production delivery]
    J --> K
    K --> L[Azure App Service: React and FastAPI]
    L --> M[Team member: charts, tables and advisory decisions]
```

This is the hosted snapshot path. An explicitly configured **live** backend can read Databricks SQL directly, but the current hosted deployment uses the saved snapshot.

## 3. What data we use

### 3.1 Prototype scope and dates

The saved dataset contains 20 medicine identifiers (`MED-001` through `MED-020`), three regions (Bengaluru, Mumbai, Hyderabad), six warehouses, and five supplier identifiers. These are prototype identifiers, not a real drug catalogue or approved vendor register.

There are 365 days of sales history: 20 medicines × 3 regions × 365 days = **21,900 sales rows**. A medicine–region pair is one time series; there are 60 such series. Warehouse positions are a different grain: the export has 120 inventory rows.

| Date or timestamp | What it means in the saved evidence |
| --- | --- |
| Simulation reference: **2025-12-31** | The business “as of” date used for the current forecast/planning simulation |
| Forecast: **2026-01-01 to 2026-01-07** | The seven dates after that reference date; these do not move forward when the browser opens |
| Table export: **2026-12-26T07:24:31.363440+00:00** | When the table rows were copied out of Databricks |
| Registry/workflow capture: **2026-12-27T08:55:25.627784+00:00** | A later observation of workflow and registry metadata |
| API `generated_at` | When a response was assembled; it does not mean the underlying records were refreshed |

The calendar date today and the simulation reference date are intentionally different. For example, expiry days in this dataset are calculated relative to 31 December 2025, not the computer's current date.

### 3.2 The 14 exported tables

All names below are in Unity Catalog `pharmashield`. Counts are from the saved export and will change only after a new export is deployed.

| Table | Rows | Meaning and main use |
| --- | ---: | --- |
| `bronze.sales` | 21,900 | Raw generated sales; DataOps ingestion counts |
| `silver.sales` | 21,900 | Validated sales by medicine, region, date, and quantity; demand history and modelling |
| `quarantine.sales` | 0 | Sales rejected upstream; empty in this export |
| `silver.inventory` | 120 | Medicine, region, warehouse, batch, stock quantity, expiry and snapshot date; detailed inventory and expiry joins |
| `silver.suppliers` | 40 | Supplier–medicine relationships, lead time, on-time delivery and qualification flag; five unique suppliers across these rows |
| `gold.inventory_summary` | 60 | Regional stock per medicine; fallback when detailed inventory is unavailable |
| `gold.forecasting_features` | 21,480 | Lag/calendar inputs plus historical quantity for modelling |
| `gold.model_predictions` | 4,320 | Historical actual quantities, predicted demand and absolute errors; baseline validation metrics |
| `gold.demand_forecasts` | 420 | 60 medicine–region series × seven future days; point forecasts |
| `gold.shortage_risk` | 420 | Forecast horizon stock projections, cumulative demand, shortage quantities and source risk labels; includes non-shortage rows |
| `gold.inventory_transfers` | 4 | Stored inter-regional redistribution proposals and status |
| `gold.expiry_risk` | 2 | Batch expiry-risk records and units at risk; this is a risk subset, not every inventory batch |
| `gold.model_monitoring` | 144 | Daily WAPE and status under normal and synthetic-surge scenarios |
| `gold.rollback_events` | 1 | Historical model rollback audit event |

The MLflow registered model, `pharmashield.ml.demand_forecast`, is a registry object, not a fifteenth exported table.

### 3.3 Types of information

| Type | Examples | Interpretation |
| --- | --- | --- |
| Transaction history | `sales_date`, `quantity`, medicine and region | Observations used as demand labels in this prototype |
| Inventory/batch state | `stock_quantity`, warehouse, batch and expiry | Stock at an exported point in time |
| Supplier metadata | Lead time, on-time rate, qualification flag | Operational prototype indicators; no real audit certificates |
| Engineered features | `lag_1`, `lag_7`, `rolling_avg_7`, calendar fields | Inputs prepared for the forecasting model |
| Model outputs | Predicted demand, cumulative shortage, transfer proposal | Upstream analytical results |
| Monitoring/audit records | WAPE, scenario, rollback event | Historical measurements and event claims |
| Captured supporting evidence | Workflow task results, MLflow run metrics, registry aliases, saved notebook output | Used to corroborate governance claims |
| Website-derived values | Summary totals, deduplicated shortages, supplier risk, prototype reorder estimates and error bands | Calculated locally; they do not overwrite source fields |

The column mapper accepts known aliases, such as `quantity` for demand and `stock_quantity` for available stock. This is a compatibility aid, not proof that similarly named real-world columns have the same business meaning.

### 3.4 Three data modes and the `auto` choice

| Setting | Behavior | Databricks SQL compute? |
| --- | --- | --- |
| `demo` | Generate a separate synthetic fixture in Python for local development | No |
| `snapshot` | Load the exported JSON bundle from disk | No |
| `live` | Read the existing Databricks tables through the SQL warehouse | Yes, when approved and the warehouse is running |
| `auto` | Use a local snapshot if its file exists; otherwise use the Python demo | No automatic switch to live SQL |

Adding credentials to `.env` does **not** make `auto` live. Live mode must be selected explicitly. A broken explicitly selected snapshot reports unavailability rather than silently presenting substitute demo data as exported results. Demo fixture numbers can differ from snapshot numbers.

## 4. How a website request works

Suppose someone opens Inventory Management and selects `MED-003`:

1. React records the page's filter values and requests `/api/inventory?medicine=MED-003`.
2. FastAPI applies authentication where enabled and validates request parameters.
3. `PharmaShieldDataService` uses the configured client. In hosted snapshot mode this is `SnapshotClient`, which reads the already-loaded JSON data rather than contacting Databricks.
4. The service maps source columns, filters records, prepares totals and chart series, and computes eligible prototype planning estimates.
5. The API returns typed JSON with provenance, summaries, records, warnings and unavailable fields.
6. React renders KPI cards, ECharts visualizations and tables. No stock is changed by this interaction.

Most frontend queries are fresh in the browser cache for 30 seconds, retry once on failure, and do not refetch simply because the browser window regains focus. Filter options use a 60-second freshness window. The backend SQL cache defaults to 60 seconds. These are caching choices, not data-refresh schedules. The application has no timed warehouse-health polling.

Filters are page-local. Selecting a medicine on Forecasting does not set a global selection on every other page. Reset clears that page's filters. On MLOps, medicine/region filters apply to prediction performance; global workflow, registry, monitoring and rollback evidence remains global.

Read the provenance banner before interpreting a number. `Unavailable` or `null` means missing evidence, not zero. An empty filtered result can also be a legitimate “no records in this selection” result. Certain legacy aggregate paths still coerce missing row quantities to zero; real-world ingestion must enforce required numeric fields rather than relying only on display safeguards.

## 5. Every application page explained

### 5.1 Executive Overview — `/`

**Question:** Where should the team look first?

The page combines inventory, shortages, expiry, forecasts, monitoring and supplier indicators. KPI cards show medicine count, stock units, unique shortage alerts, expiry exposure and model-health status. The demand pulse combines the last 14 displayed historical days with seven forecast days. Other panels compare shortage severity and regional inventory/risk, then summarize advisory signals with suggested review destinations.

Medicine and region filters narrow applicable supply-chain values. Model-health evidence remains a global historical measurement. The advisory list is a selection of signals, not a complete audit ledger: its shortage signal specifically checks for Critical shortages, while High shortages remain visible in the shortage KPI and detail page.

**Why it matters:** a high total stock figure can coexist with local medicine shortages because stock is in the wrong region or SKU. Use this page to navigate to evidence, not as an order-execution screen.

**Saved example:** 20 medicines, 122,843 stock units, four unique shortage pairs with 1,290 peak shortage units, and 1,966 expiry-risk units. Recorded monitoring is Degraded with a latest displayed WAPE of 37.72%. These are saved prototype results, not today's operating position.

### 5.2 Demand Forecasting — `/forecasting`

**Question:** What demand is predicted, and how much confidence is justified?

The page reads `silver.sales` and `gold.demand_forecasts`; snapshot diagnostics also use `gold.model_predictions` and the attached recursive-validation report. It shows:

- Seven-day forecast total and exact forecast dates.
- Historical daily average for the displayed history.
- Historical versus forecast lines, with zoom and legend controls.
- A daily forecast schedule.
- Medicine–region demand-surge signals.
- Labelled historical error-band diagnostics when enough data exists.
- The saved seven-horizon recursive backtest and its coverage results.

Medicine/region filters select the time series to aggregate. Date controls select **historical** sales; they do not generate a new future forecast or alter the stored seven-day forecast window. With no date range, the chart shows the last 60 historical dates. In snapshot/live processing, surge baselines are formed from historical rows passing the selected dates; without dates they use the fetched history, even though the chart displays only the last 60 days. The displayed historical-average KPI and the surge baseline can therefore use different windows.

**Surge rule:** forecast mean demand at least 25% above the matching historical mean. A missing or nonpositive baseline cannot establish a surge. The saved selection across all series has zero surge alerts; the separate MLOps stress experiment can still show deterioration.

**Uncertainty:** the source forecast table has no lower/upper bounds. Optional `Est. Lower` and `Est. Upper` values are separately derived diagnostics, not invented source bounds. Aggregate held-out coverage is 75% against a 90% target. Recursive coverage also fails its target; see section 7. A narrow-looking chart band is not a guarantee.

**Saved example:** 51,689 predicted units across 1–7 January 2026.

### 5.3 Shortage Intelligence — `/shortages`

**Question:** Which medicine–region pairs may exhaust available stock?

The page reads `gold.shortage_risk`, excludes rows whose known shortage quantity is zero or negative, and displays regional totals, severity counts and a horizon ledger. Medicine, region and expected-shortage date filters are supported.

The upstream table contains cumulative demand/stock projections. Conceptually, absent inbound replenishment, projected stock decreases as cumulative forecast demand is consumed; a deficit is the amount below zero. The website reads these stored results rather than rerunning the upstream stock simulation.

**Deduplication matters:** if cumulative shortages are 50, 100 and 150 units for the same medicine and region on successive days, the peak exposure is **150**, not 300. The KPI takes the peak per medicine–region pair and then sums those peaks. It retains the earliest shortage date and highest observed severity for that pair.

The saved 420-row source table yields nine positive-shortage horizon rows across four unique pairs. Their combined peak is 1,290 units and all four are High according to the saved source labels. The ledger currently renders up to 100 detail rows; large deployments need pagination.

**Why it matters:** it prioritizes replenishment or redistribution review. A source risk label is not a calibrated probability of a stockout.

### 5.4 Inventory Management — `/inventory`

**Question:** Where is stock, and which positions deserve planning review?

The page uses detailed `silver.inventory`, falling back to `gold.inventory_summary` if necessary. It shows stock by warehouse and region, medicine/warehouse counts, and a table with two tabs. Filters cover medicine, region and warehouse.

**Stock balances tab:** source-derived stock records. The current export provides 120 positions. Reserved stock, business safety thresholds and assigned suppliers are absent. Accordingly, unknown reservations are not reported as zero, and missing recorded safety stock cannot justify a zero “low cover” result. Where recorded thresholds exist, below-threshold positions can be counted. Regional fallback records are labelled Aggregate and cannot support actual warehouse detail.

**Prototype planning tab:** explicitly estimated planning values based on forecasts and supplier metadata. The planner requires seven complete forecast days after the reference date, combines batches into warehouse positions, and splits a medicine–region's average daily forecast equally among warehouses holding that SKU, including zero-stock positions. It then calculates:

```text
warehouse daily demand = regional seven-day forecast / 7 / warehouse count
suggested safety stock = ceil(warehouse daily demand × 1 day)
gross days of cover = gross on-hand stock / warehouse daily demand
suggested reorder point = ceil(daily demand × (candidate lead time + 1 day))
replenishment review = gross stock < suggested reorder point
```

Candidate suppliers must have a qualifying prototype flag and valid per-medicine lead time/on-time rate. Ranking is highest on-time rate, then shortest lead time, then supplier ID. A candidate is not a contract assignment or regulatory approval. Warehouse filters are applied after allocation so choosing one warehouse does not inflate its estimated share.

**Example only:** a 1,400-unit regional forecast across two warehouses gives 100 units/day per warehouse. With a five-day supplier lead time, suggested safety stock is 100 and reorder point is 600. Gross stock of 450 gives 4.5 days of gross cover and a replenishment-review flag.

The saved prototype produces 120 estimates and 23 replenishment reviews. Gross cover ignores unknown reservations and can overstate usable cover. A zero-demand case gets a descriptive state rather than infinite cover. These additional planning estimates are currently implemented in snapshot mode; merely switching to live mode does not enable the same attached prototype calculations automatically.

### 5.5 Redistribution — `/transfers`

**Question:** What stored stock rebalancing proposals should a planner review?

The page reads `gold.inventory_transfers`, displays source-to-destination corridor totals, and lists medicines, proposed quantities and recorded approval status. A region filter matches either the source or destination. The saved export has four pending proposals totalling 1,290 units.

The website **does not solve a new transport optimization problem** when a filter changes. It presents the upstream proposals. An absent status is displayed as Pending Approval, which is an advisory default rather than evidence that an enterprise approval system created a task.

The current proposals do not establish freight cost, transport capacity, transit time, receiving capacity, batch eligibility, shelf-life feasibility or actual dispatch. Review those in the relevant operational systems before moving goods. The interface has no transfer-execution or approval-write endpoint.

### 5.6 Expiry Intelligence — `/expiry`

**Question:** Which exported at-risk batches need shelf-life review?

The page reads `gold.expiry_risk` and joins `silver.inventory` by medicine, region and batch to recover warehouse details. If days remaining are missing, it derives them from expiry date minus the snapshot reference date. It displays units by expiry bucket and an ordered batch watchlist; medicine and region filters apply.

Default buckets are ≤30 days Critical, 31–60 High, 61–90 Medium and over 90 Low. Recognized source severity can take precedence. The two saved risk batches have 10 and 15 days remaining relative to 31 December 2025, totalling 1,966 units.

“Batches monitored” counts the risk-table subset, not every batch in inventory. Already-expired batches would also satisfy the current ≤30-day code path; a real operational implementation needs an explicit expired/quarantined state and eligibility controls. A first-expiry-first-out review is a suggested planning action, not a release authorization.

### 5.7 Supplier Intelligence — `/suppliers`

**Question:** Which suppliers have operational reliability concerns?

The page reads the 40 supplier–medicine rows in `silver.suppliers`, calculates rule-based indicators and groups them into five unique supplier scorecards. Lead times and on-time rates are averaged within each supplier; risk uses its worst source-record score and combines the reasons. Qualification is shown as mixed if the underlying statuses differ.

The chart compares lead time and on-time rate. Rule cards and the scorecard explain the indicators. The exact additive scoring implementation is in section 6; do not interpret one threshold card alone as the final combined rating.

A supplier-region filter needs supplier region metadata. The current supplier export has no region column, so selecting a region can legitimately return no matching supplier rows. It is not inferred from inventory locations.

The saved dataset counts five prototype-qualified suppliers, average lead time 5.8 days, average on-time delivery 79.8%, and two High-risk suppliers. All can be “qualified” yet still perform poorly: the qualification flag and delivery reliability describe different things. These averages are not transaction-volume-weighted real-world vendor KPIs.

### 5.8 DataOps Control Center — `/dataops`

**Question:** Are the expected data layers present, and what did the export contain?

The page shows Bronze/Silver counts, quarantine count, a validation pass-rate ratio, layer volumes, rejection-reason breakdown where a reason column exists, and the status/columns/counts of all 14 expected tables.

```text
displayed validation pass rate = Silver sales row count / Bronze sales row count × 100
```

The saved result is 21,900 Bronze rows, 21,900 Silver rows, zero quarantined rows and 14 accessible exported tables. The quarantine schema has no rejection-reason column, so no reason distribution can be reconstructed from this empty export.

“Healthy” here largely means present/readable with available counts. It does **not** certify completeness, freshness, legal compliance, absence of duplicates or correctness of every value. Zero quarantine rows proves only that this snapshot recorded none, not that every possible quality problem was tested. The website reports upstream validation; it does not rerun notebook 02 or define a complete enterprise quality policy. Gold volume sums rows from different analytical tables and must not be interpreted as unique business transactions.

### 5.9 MLOps Control Center — `/mlops`

**Question:** How well did the model perform, what deteriorated, and what execution evidence exists?

This page combines three APIs: `/api/model-performance`, `/api/monitoring` and `/api/rollback`.

| Panel | What it actually represents |
| --- | --- |
| Model MAE, RMSE and Validation WAPE | Metrics recomputed from stored baseline actual/prediction rows; medicine and region filters apply |
| Actual vs Predicted Demand | Daily aggregate chart for the selected historical validation rows |
| Normal vs Simulated Surge | Average recorded monitoring metrics by scenario; global evidence |
| Monitoring alert | Health interpretation of recorded WAPE against the demo threshold |
| Captured Model Registry Evidence | Alias/version, MLflow metrics and matching workflow evidence at a specific capture time |
| Verified Lakeflow Task Results | Captured successful task results from an existing workflow run |
| Model Rollback Events | Historical rollback rows with separately checked execution evidence |

In the saved export, baseline validation is MAE **8.68 units**, RMSE **10.93 units**, WAPE **7.80%**. Monitoring contains a separate synthetic stress scenario: latest displayed WAPE **37.72%**, peak **40.00%**. Registry evidence separately verifies demo promotion to version **3**, with challenger holdout WAPE **11.6078%**.

These numbers can all be correct together because they concern different data, experiments, dates and model states. Promoting an alias does not rewrite historical baseline forecasts or stress-monitoring records. The monitoring table lacks a model-version column, so its version is displayed as Unverified; the registry panel has separate captured alias evidence.

Opening this page does not train, promote or roll back a model. See sections 7–9 for the actual mechanisms.

### 5.10 System Architecture — `/architecture`

**Question:** How do the platform components fit together, and what exists versus future scope?

The page shows workspace/catalog/model identifiers, the layer flow, descriptions of notebooks 01–10 and an implementation roadmap. It is an architectural reference with metadata, not a live orchestration console or proof that every diagrammed notebook ran in the latest workflow.

The current captured workflow has **nine task results**, even though there are ten described notebooks. Its task list is not a one-to-one execution record of notebooks 01–10. Historical rollback evidence is corroborated separately. Use actual task results and job configuration to establish execution and dependencies.

## 6. Rules and thresholds

These are prototype decisions, not universal pharmaceutical business standards. Their implementation locations are linked in section 18.

### 6.1 Supply-chain rules

| Area | Exact current behavior |
| --- | --- |
| Forecast horizon | Seven days in the current saved forecast; stored dates are authoritative |
| Demand surge | `(forecast daily mean − historical daily mean) / historical daily mean × 100 >= 25`; insufficient baseline cannot establish a surge |
| Shortage eligibility | Known shortage quantities ≤0 are omitted from positive-risk records |
| Shortage totals | Peak cumulative quantity once per medicine–region, summed across pairs |
| Shortage severity | Recognized upstream severity takes precedence. Otherwise: quantity ≥400, or supplied days-to-shortage ≤2, is Critical; then quantity ≥200 or supplied days ≤4 is High; then quantity ≥75 is Medium; otherwise Low |
| Days-based shortage rule | Used when days-to-shortage is supplied, such as demo mode. Snapshot/live shortage normalization currently passes source severity and quantity, not days-to-shortage |
| Expiry severity | Recognized source severity first; otherwise ≤30 Critical, ≤60 High, ≤90 Medium, >90 Low; missing days Unknown |
| Recorded low-stock indicator | Known source available stock strictly below a mapped source safety threshold; missing threshold means unavailable |
| Prototype safety buffer | One allocated forecast day, rounded up |
| Prototype reorder review | Gross stock strictly below `ceil(allocated daily demand × (candidate lead time + 1))` |
| Prototype candidate qualification | A qualifying per-medicine flag plus valid supplier ID, nonnegative lead time and 0–100% normalized on-time rate |
| Candidate ranking | Highest on-time rate, then shortest lead time, then supplier ID |

The shortage-severity fallback is ordered. A small quantity can still be Critical if the days-based condition is supplied and met. Conversely, a recognized source label can produce a different result from fallback quantity thresholds.

### 6.2 Supplier scoring: the actual additive implementation

| Input | Score added |
| --- | ---: |
| Lead time ≥14 days | 2 |
| Lead time ≥10 and <14 days | 1 |
| Lead time <10 days | 0 |
| On-time rate <85% | 2 |
| On-time rate ≥85% and <92% | 1 |
| On-time rate ≥92% | 0 |
| Nonempty status outside the evaluator's accepted `qualified`, `approved`, `active`, `true` values | 1 |

**Final score:** 0 = Low; 1–2 = Medium; ≥3 = High. For supplier scorecards, the maximum score across that supplier's source records determines its risk. Boolean qualification is normalized to Qualified/Unqualified first. Supplier qualification counts and planning candidate eligibility use their own stricter accepted flags; a risk evaluator's accepted status is not automatically a procurement qualification.

For example, 15-day lead time alone adds 2 and gives **Medium**, not High. Add 80% on-time delivery and the total becomes 4, which is High. Some short UI rule descriptions describe individual factors informally; this combined scoring is the authoritative calculation.

### 6.3 Model, validation and delivery gates

| Gate | Exact criterion | Consequence |
| --- | --- | --- |
| Dashboard model health | WAPE <10.8% Healthy; 10.8% to <12% Watch; ≥12% Degraded; missing WAPE Unavailable | Advisory display/retraining recommendation only |
| Notebook 09 retraining condition | Exactly three latest available `DEMAND_SURGE_TEST` rows must exist and **all have WAPE >12%** | If false, notebook exits “Retraining not required”; it does not train |
| Challenger acceptance | WAPE ≤12% **and** relative improvement over the comparison model ≥5% | Demo approval/promotion branch in notebook 09 |
| Website promotion verification | Acceptance gates plus READY model version, matching FINISHED MLflow run/version, PASSED validation tag, matching successful `retrain_model` task/job and parent run, expected model identity, capture timestamp and champion alias | Display “Demo promotion verified” only when all required evidence matches |
| Historical error-band prerequisites | At least 40 complete, nonduplicated historical dates at the displayed aggregation; consistent forecast series; valid nonnegative numbers | Otherwise diagnostics are insufficient/unavailable |
| Error-band target | 90% empirical coverage; calibrate on first half, evaluate on later half | Warn if coverage is below target; do not present it as a guaranteed interval |
| Recursive validation | At least 20 calibration and 20 later eligible evaluation origins per horizon; each horizon needs coverage ≥90% | A completed execution can still fail every statistical gate |
| Model rollback fallback health | Sample predictions must all be finite and nonnegative; restored alias readback must equal target | Restore and SUCCESS if healthy; BLOCKED if fallback validation fails |
| CI gate | Backend regression suite, frontend build/typecheck and package creation must pass | Failed Build prevents deployment |
| Production gate | Explicit production parameter, main branch, passing Build, not a PR run, protected environment approval | Only then run delivery |
| Release integrity | Code ZIP must match the build's source commit, pass path/content checks and attach a valid snapshot | Invalid package fails before upload |
| Post-deployment smoke | Public `/healthz` returns 200/`{"status":"ok"}`; unauthenticated `/` and `/api/overview` return 401 with Basic challenge | Pipeline step fails if checks do not pass; no automatic rollback step exists |

**Boundary detail:** exactly 12% is Degraded for dashboard health, does not satisfy notebook 09's strict `>12` retraining test, and can satisfy the separate `≤12` challenger-acceptance gate. These are distinct implemented policies, not one interchangeable rule. The retraining code checks the latest three available scenario rows, not a separately verified uninterrupted daily calendar sequence.

## 7. How the forecasting model works

### 7.1 Features and target

The model predicts **quantity units** for a medicine and region. It does not predict disease incidence, prescribe treatment, or generate purchase orders.

| Input | Meaning |
| --- | --- |
| `medicine_id`, `region` | Categorical identity of the series |
| `lag_1` | Previous day's quantity |
| `lag_7` | Quantity seven days earlier |
| `rolling_avg_7` | Mean of the preceding seven observed/predicted quantities |
| `month`, `day_of_week` | Calendar pattern inputs |

For the captured retraining and recursive-validation code, the rolling mean uses a one-step shift before the rolling calculation, so the target day's quantity does not leak into its own feature. Day-of-week encoding follows the notebook's Spark-style convention (Sunday 1 through Saturday 7); equivalent encoding must be preserved in any new inference path.

Medicine and region are one-hot encoded with `handle_unknown="ignore"`; numeric features pass through. An unseen identifier can therefore be encoded without a category error, but that does not establish reliable forecasts for a new medicine or region.

### 7.2 Baseline training and stored predictions

Captured notebook 05 sorts dates and uses a chronological approximately 80%/20% date split. It fits a scikit-learn pipeline with XGBoost: 150 estimators, maximum depth 4, learning rate 0.05, random seed 42 and two workers. Negative predictions are clipped to zero.

It logs parameters, metrics, signature and model artifact in MLflow, registers a model version in Unity Catalog, sets the Candidate alias, and writes historical test predictions to `gold.model_predictions`. A lag-seven seasonal baseline is also evaluated. The saved registered baseline reference is version 1; rerunning a registration notebook can create another version and is not an idempotent website read.

### 7.3 What seven-day recursive forecasting means

For the first future day, the model uses historical lag values. For later days, actual future sales are unknown, so earlier predictions enter the lag/rolling history. Errors can compound across the horizon. The website reads the already-materialized `gold.demand_forecasts`; it does not load XGBoost and make predictions on each browser request.

Changing an alias to version 3 does not, by itself, regenerate that forecast table. The captured forecast/backtest baseline is version 1, and an inference path pinned to version 1 remains pinned until deliberately changed.

### 7.4 MAE, RMSE and WAPE

For actual quantities `a` and predictions `p`:

```text
MAE  = sum(abs(a − p)) / number of observations
RMSE = sqrt(sum((a − p)^2) / number of observations)
WAPE = 100 × sum(abs(a − p)) / sum(abs(a))
```

MAE is average error in quantity units. RMSE penalizes larger errors more strongly. WAPE expresses absolute error relative to actual volume; if total actual volume is zero it is undefined, not automatically zero.

**Example only:** actual `[100, 200]`, prediction `[110, 180]` gives MAE 15 units, RMSE about 15.81 and WAPE 10%. WAPE is not classification accuracy, and `100 − WAPE` should not be presented as a validated probability of being correct.

The line chart aggregates predictions by date. Metrics are calculated from the selected row-level pairs, so a visually close aggregate line can hide errors that cancel between medicines or regions.

### 7.5 Error bands and the failed coverage checks

The snapshot-only diagnostic aggregates matching historical actual/prediction series by date, uses the first half of complete dates to calibrate a symmetric absolute-error radius, and evaluates on the later half. The calibration radius is the sorted absolute error at rank `ceil((n + 1) × 0.90)`. Forecast bounds use point forecast ± radius, clip the lower bound at zero and round outward.

For all series there are 36 calibration days and 36 evaluation days. Coverage is **75%**, below the **90%** target. Those are stored one-step historical diagnostics; they do not establish seven-day recursive coverage.

An additional separately approved read-only backtest loaded baseline version 1 and made actual recursive predictions at historical rolling origins. It separated evaluation origins until calibration labels were available. The completed run reported:

| Horizon | Empirical aggregate coverage | Aggregate WAPE |
| --- | ---: | ---: |
| Day 1 | 78.79% | 1.93% |
| Day 2 | 68.75% | 2.27% |
| Day 3 | 64.52% | 2.60% |
| Day 4 | 56.67% | 3.00% |
| Day 5 | 58.62% | 3.37% |
| Day 6 | 50.00% | 3.85% |
| Day 7 | 40.74% | 4.27% |

All coverage gates failed. “Job succeeded” means the evaluation executed successfully, not that the model's intervals passed. Aggregate WAPE here is a different aggregation from per-series training/validation WAPE and must not be compared as though it were the same experiment. Overlapping time-series origins remain dependent; this backtest is not a distribution-free guarantee. Improving intervals requires a reviewed modelling change and fresh evaluation, not tuning on these already-inspected evaluation outcomes.

## 8. How MLOps works

MLOps tracks the lifecycle around the model: preparation, evaluation, versioning, monitoring, conditional retraining, promotion, rollback and evidence.

### 8.1 The upstream notebooks

| Notebook | Responsibility |
| --- | --- |
| `01_data_generation` | Produce synthetic sales, inventory and supplier inputs |
| `02_data_validation` | Apply the upstream quality stage and isolate rejected sales |
| `03_medallion_pipeline` | Prepare Bronze/Silver/Gold Delta structures |
| `04_feature_engineering` | Build lag and calendar features |
| `05_model_training` | Train/register baseline and store historical predictions |
| `06_shortage_prediction` | Produce seven-day forecasts and shortage projections |
| `07_inventory_optimization` | Prepare advisory redistribution and expiry outputs |
| `08_model_monitoring` | Record scenario-based performance measurements |
| `09_automated_retraining` | Check degradation, evaluate a challenger and update demo aliases according to its gates |
| `10_model_rollback` | Demonstrate simulated-failure fallback, alias readback and audit logging |

These notebooks are existing Databricks assets. The website repository describes them and contains optional validation utilities; it is not the full version-controlled source of all ten upstream notebooks. Their presence in an architecture page is not proof of execution. The latest captured workflow result, run `997682855000617`, contains nine successful tasks, including a retraining task.

### 8.2 Detecting degradation and deciding to retrain

The dashboard interprets monitoring WAPE using its Healthy/Watch/Degraded rule. It does not infer that training happened just because an error threshold was breached. A source `status` such as a health label is not the same as an execution decision.

In captured notebook 09, the actual training branch requires the latest three `DEMAND_SURGE_TEST` rows all to exceed 12% WAPE. If that condition fails, the notebook exits. If it passes, the demo creates a challenger experiment.

The existing monitoring table is primarily an error-based scenario demonstration. The export has no separate statistical drift score. No population-stability-index or feature-distribution drift detector should be claimed simply because a page uses the word “drift.”

### 8.3 The challenger experiment

Notebook 09 reads Silver sales into memory, asserts nonnegative quantities and no duplicate medicine–region–date keys, and simulates new demand by multiplying the final 14 days' quantities by **1.6**. It recomputes lag features, gives recent shifted training observations **4×** sample weight, and holds out the final seven days.

The challenger uses 200 XGBoost estimators, depth 5 and learning rate 0.05. It is compared with the explicitly loaded **version 1** model on that experiment's holdout. The code does not dynamically choose whichever alias currently happens to be champion.

Acceptance requires challenger WAPE ≤12% and relative improvement ≥5%:

```text
relative improvement % = 100 × (comparison WAPE − challenger WAPE) / comparison WAPE
```

This synthetic shift is a controlled demonstration, not newly ingested real-world observations. In a real deployment, use actual delayed labels and a defensible validation window rather than multiplying historical demand to simulate the operating environment.

### 8.4 Registration, aliases and promotion

The notebook records the challenger in MLflow and registers a version even when its validation is rejected. A registered version is not automatically an approved model.

- `DemoChallenger` identifies the new candidate version.
- If approved, `DemoPrevious` is set to 1 and `DemoChampion` to the accepted version.
- If rejected, the captured notebook retains/sets `DemoChampion` to 1.
- The original Candidate alias remains a separate reference.

The saved registry observation has Candidate → 1, DemoChallenger → 3, DemoChampion → 3 and DemoPrevious → 1. Version 3's experiment records comparison WAPE **16.6510%**, challenger WAPE **11.6078%**, relative improvement **30.29%** and validation tag PASSED.

The website independently checks these metrics, registry status and matching successful task/run identifiers before marking promotion verified. It neither performs promotion nor proves that a model-serving endpoint was deployed. There is no online model-serving endpoint in the current website path.

### 8.5 What is and is not automatic

The Databricks demo notebook can conditionally train and update aliases **when that notebook/workflow is executed**. Application CI/CD does not run it. Browser navigation does not run it. The hosted snapshot does not continuously observe the registry. No new recurring model retraining or snapshot-refresh schedule was installed by the application CI/CD setup.

The captured notebooks use fixed baseline and demo aliases; production approval orchestration, staged model-serving rollout, automatic real incidents and post-promotion reforecasting would require additional implementation.

## 9. Model rollback: when, why, and how

### 9.1 What the demo actually triggers on

Captured notebook 10 sets `simulate_failure = True`, giving the action `ROLLBACK_REQUIRED`. The historical reason is `SIMULATED_DEPLOYMENT_FAILURE`. It is a deliberate recovery demonstration, not a production outage automatically detected by website WAPE.

If DemoChampion is not version 1, the notebook targets that alias and uses DemoPrevious as fallback. If the champion is already 1, it exercises a separate RollbackSandbox alias so the demo can test fallback in isolation.

The notebook loads the fallback model and predicts on a ten-row feature sample. It requires every prediction to be finite and nonnegative. If healthy, it sets the selected alias to the fallback version, reads it back, asserts the version matches, and appends an audit row. A failed fallback check produces BLOCKED. When rollback is not required, the branch records NOT_REQUIRED.

This smoke test establishes basic fallback inference/readback, not complete business performance, latency, safety or real-world suitability. Merely rejecting a challenger in notebook 09 is different from a post-deployment rollback in notebook 10.

### 9.2 Why the website requires more than a SUCCESS row

A table can contain the word SUCCESS without proving the associated operation occurred. The historical verification correlates saved notebook execution output with the event:

- Execution timing must exist without notebook error outputs.
- The restore cell must contain the alias update, alias readback and target-version assertion, and print successful restoration.
- Preceding output must agree with source and target versions.
- The subsequent audit cell must start within 60 seconds of restoration completion.
- The event timestamp must fall within the audit cell's execution window.
- Displayed audit alias, versions, reason and SUCCESS status must match the saved row; displayed event time must agree within 1 ms.

The current saved event verifies **version 2 → version 1**, with audit timestamp **2026-12-25T11:27:48.117610 UTC**. The later registry observation shows DemoChampion → 3. Those are different points in time, so the later alias does not invalidate the earlier verified event.

The website displays this result and does not rerun the rollback notebook. The API also supports explicit execution/model-state verification fields where provided; an ordinary source status or a later alias observation alone is insufficient.

## 10. How the Databricks snapshot is extracted

### 10.1 What a snapshot is here

It is an application JSON export containing table **column names and rows**, counts and provenance. It is not a Delta Lake clone, a complete database backup, raw Parquet storage, an MLflow model artifact or a copy of the Databricks workspace. Typed Delta schemas/history, privileges and storage metadata are not preserved by the table-row export.

The normal file is `snapshots/pharmashield.json`, excluded from Git. The snapshot-backed app loads it into memory at startup and offers the same table-reading interface used by the data service.

### 10.2 Extraction, step by step

1. **Obtain cost approval and identify the existing warehouse.** The exporter requires `--allow-cloud`; this flag acknowledges approved SQL cost, not an instruction to start compute automatically.
2. **Configure server-side connection values.** The hostname, SQL warehouse HTTP path, token, catalogue and snapshot path are read from local environment configuration. No token is put in the frontend or JSON export. Databricks itself should restrict the identity to the required read access.
3. **Start the existing SQL warehouse manually for the approved export.** `DatabricksClient` checks `/api/2.0/sql/warehouses/{id}` before opening a SQL connection and requires RUNNING. It refuses a stopped warehouse rather than intentionally auto-starting it.
4. **Loop over the fixed 14 expected tables.** For each, execute `DESCRIBE TABLE` to discover column names, then `SELECT * FROM catalog.schema.table` through the Databricks SQL Connector. The exporter reads all rows, not the smaller dashboard page limits, and disables query-result caching for this operation.
5. **Normalize values.** Connector rows become dictionaries. Dates/timestamps become ISO strings and supported numeric types become JSON-compatible values. No transformed dashboard summaries are substituted for the source rows.
6. **Build provenance.** Each table contains `columns`, `row_count` and `rows`. Top-level fields include format version 1, source `databricks`, catalogue, a timezone-aware export timestamp and reference date. The current exporter derives reference date from the maximum `silver.sales.sales_date`.
7. **Save atomically.** Only after all table reads complete, write a temporary JSON file in the destination directory with non-finite JSON numbers disallowed, flush it, call `fsync`, then replace the destination with `os.replace`. An unsuccessful read or save preserves the previous destination file.
8. **Stop the warehouse after the approved session.** The exporter does not automatically stop it. A state check and an asynchronous warehouse transition can race; a person must still manage the approved compute session.
9. **Validate/load.** `SnapshotClient` checks format/source, expected catalogue, timezone-aware timestamp, reference-date format, table identifiers, column-name lists, row-count consistency and exact row keys. It reports invalid snapshots rather than pretending they are live results.

An illustrative bundle shape—these are example placeholders, not a runnable full snapshot—is:

```json
{
  "format_version": 1,
  "source": "databricks",
  "catalog": "pharmashield",
  "exported_at": "2026-12-26T07:24:31.363440+00:00",
  "reference_date": "2025-12-31",
  "tables": {
    "pharmashield.silver.sales": {
      "columns": ["medicine_id", "region", "sales_date", "quantity"],
      "row_count": 1,
      "rows": [
        {"medicine_id": "MED-001", "region": "Mumbai", "sales_date": "2025-12-31", "quantity": 100}
      ]
    }
  }
}
```

Atomic **file replacement** does not make the SQL reads a cross-table transaction. Tables are read sequentially without a shared Delta version/time-travel pin. With upstream writes running concurrently, different tables could reflect different instants. For operational use, export a coordinated completed data batch or implement recorded consistent versions.

### 10.3 Adding MLOps evidence without running SQL

The separate metadata-capture script uses authenticated **GET** management API calls to read:

- Unity Catalog registered-model aliases and versions.
- Selected MLflow runs, metrics, validation tags and workflow identifiers.
- The existing Lakeflow job and recent task results.
- Optionally, a JUPYTER export of notebook 10's **saved outputs** to corroborate rollback.

It attaches `workflow_evidence`, `registry_evidence` and optional `rollback_evidence`, preserving table rows and the original table export timestamp. It writes atomically and refuses to overwrite a snapshot that changed during capture. This script does not start the SQL warehouse, execute notebooks, retrain, or modify aliases.

The recursive backtest is a third, separate path: it actually runs a new read-only validation notebook on approved compute and can attach `recursive_validation`. Do not confuse management metadata capture with that compute-consuming evaluation. The previously approved backtest was one run with a 600-second timeout and zero automatic retries; it should not be rerun as routine documentation or deployment work.

### 10.4 Controlled refresh procedure

Run from the project root **only after the required authorization and warehouse start**:

```bash
# SQL read/export: consumes approved warehouse compute
npm run export:snapshot -- --allow-cloud

# Management GETs: attach fresh evidence; no warehouse start or notebook execution
npm run capture:metadata -- --include-rollback

# Local validation/compression only
npm run prepare:secure-snapshot
```

Stop the approved warehouse session. A fresh table export creates a fresh bundle, so capture metadata again afterward. A previous recursive-validation report is not automatically refreshed or guaranteed applicable to changed data/models; attach only reviewed compatible evidence.

The compression helper validates the bundle, creates deterministic gzip with no incidental gzip timestamp, and writes `dist/pharmashield-snapshot.json.gz`. Current release tooling limits decompressed snapshot size to 64 MiB and the Secure File archive to 10 MiB. The existing bundle is roughly 9 MB raw and below 1 MB compressed.

Upload a **versioned** archive to Azure DevOps **Pipelines → Library → Secure Files**, authorize only the release pipeline, and select that file via the `snapshotSecureFile` release parameter. Secure Files are immutable; retaining versioned files makes data-release traceability and recovery easier than replacing the sole original. Never upload `.env` or credentials.

The Deploy stage downloads the protected file, validates it, verifies the tested code artifact's source commit and attaches raw JSON at `snapshots/pharmashield.json` inside the release ZIP. It then deploys the ZIP. Until that release completes, the hosted app still has its previous bundled snapshot.

For local use, select snapshot/auto and restart the backend after replacing the file. It is loaded at service startup; editing it on disk does not hot-refresh an existing process. For hosted use, redeploy/restart through the controlled release path. Browser refresh alone cannot extract new Databricks rows.

## 11. Deployment and authentication

The application link is [pharmashield-ajay-bc01b4.azurewebsites.net](https://pharmashield-ajay-bc01b4.azurewebsites.net).

The recorded deployment uses an existing Linux Azure App Service with an **F1 Free** plan in resource group `pharmashield-web-rg`. That hosting tier was verified on 27 December 2026; this guide does not recheck current billing or quota. No always-running Databricks warehouse is needed for the snapshot site.

React is built into static files; FastAPI serves those files and the API from the same web app. Azure uses Python 3.12 and starts:

```bash
python -m uvicorn startup:app --host 0.0.0.0 --port 8000
```

The production entry point supplies static/snapshot paths and enables required authentication. App Service settings hold the dashboard login. Current authentication is one application HTTP Basic login over HTTPS, covering pages, assets, APIs and API docs. It is **not** individual team SSO or role-based application permissions. Azure DevOps users and Azure identities are separate from this dashboard login.

`/healthz` is a public minimal process check. It does not establish that all tables are complete, all business calculations are correct, or Databricks is reachable. Authenticated `/api/health` provides more application/source context. This distinction is why a green infrastructure check and an unavailable business panel can coexist.

The release package contains code, built frontend and the protected synthetic snapshot; it excludes environment files and Databricks tokens. Live SQL access would require a separately reviewed hosting configuration and credentials. The current Basic login should be replaced with individual identity integration before treating this as a production multiuser system.

## 12. What CI/CD does

**CI** means continuous integration: automatically checking whether a proposed code change builds and passes tests. **CD** here means controlled continuous delivery: a tested release is prepared for production but requires an explicit release choice and environment approval.

The code is in [GitHub](https://github.com/ajay-gupta-gh/Pharmashield). [PharmaShield-CI-CD in Azure DevOps](https://dev.azure.com/PharmaShield/PharmaShield/_build?definitionId=1) uses `azure-pipelines.yml` from that repository.

### 12.1 What happens after a push or pull request

Updates to main trigger batched CI. Pull requests targeting main trigger PR checks; obsolete PR checks can be cancelled. Build uses a Microsoft-hosted Ubuntu agent with Python 3.12 and Node 22:

1. Check out the source commit without persisting Git credentials.
2. Install backend and frontend dependencies.
3. Run backend regression tests in local demo mode and publish JUnit results.
4. Build and type-check the frontend. The current frontend check is a build/typecheck, not a comprehensive browser end-to-end suite.
5. Create a **code-only** ZIP and `build-info.json` identifying source commit and build ID.
6. Publish artifact `pharmashield-code`.

The first verified hosted run passed **96 backend tests**, frontend checks, delivery and smoke checks; a subsequent main push also passed automatic CI. These are recorded results, not a claim that this guide reran all tests.

Normal CI does not receive the production snapshot or Azure deployment credentials, query Databricks, retrain models, change infrastructure or automatically deploy. The release parameter `deployProduction` defaults to false. A working CI trigger also does not, by itself, configure a mandatory GitHub branch-protection policy; enforce required checks/review separately if the team needs merges to be blocked.

### 12.2 What happens for a production release

Choose **Run pipeline**, branch **main**, and enable **Deploy this tested main commit to production**. Build must pass. The Deploy stage is excluded from ordinary CI and PR runs; when included, it also checks main/not-PR and waits for the protected environment approval.

After approval, it downloads the tested code artifact and selected Secure File, validates and combines them, then uses AzureCLI to ZIP-deploy to the **existing** web app. It runs health and authentication-boundary smoke checks afterward.

The Azure connection is `pharmashield-azure-wif`: workload identity federation exchanges a short-lived job identity for Azure access instead of storing a long-lived application client secret. The deployment identity has Website Contributor scoped to this web app. Protected environment `pharmashield-production`, the connection and Secure File are authorized only for the intended pipeline.

No Databricks job is part of this YAML. No Terraform apply, plan creation, deployment slot, SQL warehouse start or model-alias update is part of delivery. Build has a 20-minute job timeout; production deployment has a 30-minute job timeout, with a 20-minute Azure ZIP-deploy command timeout.

The configured production approval is a **website-release approval**. It must not be described as a gate protecting every alias update inside the separate Databricks notebooks.

### 12.3 What these checks do not prove

CI proves the covered code checks passed for that commit. Snapshot validation proves structural consistency under implemented checks, not real-world business correctness. Post-release smoke proves basic process and authentication behavior, not a full load, browser, model-quality or all-API audit. A failed smoke check marks the run failed; the YAML has no automatic rollback command.

The initial organization setup verified a free hosted-agent allowance. Hosting/agent usage remains subject to current account limits; this guide creates no new resources or paid capacity. Snapshot compression and dashboard refresh do not start Databricks compute.

## 13. Application rollback and data recovery

| Operation | Trigger/example | What changes | Current mechanism |
| --- | --- | --- | --- |
| Model rollback | Simulated model deployment failure in notebook 10 | Selected MLflow model alias and audit event | Deliberate upstream notebook execution, fallback smoke check and readback |
| Application rollback | A new web release is broken | Hosted backend/frontend code release, with the intentionally selected snapshot | Owner reruns Deploy from an earlier successful production-enabled pipeline run |
| Snapshot recovery/refresh | Wrong, stale or incomplete exported data | JSON bundle delivered to the app | Select a compatible retained/versioned Secure File or make a newly approved export and deliver it |

For an application incident, inspect the failed run and app behavior, identify a previously successful release, confirm its code artifact is still retained and choose the intended compatible snapshot, then rerun that earlier run's Deploy stage and approve the environment check. The source-version check must match that run's artifact; do not edit a ZIP manifest to defeat it.

There is no F1 deployment slot or instant blue/green switch in this setup. ZIP deployment can restart the application. If an earlier run never included Deploy, or its artifact has expired, it cannot simply be used as a ready historical deployment stage; prepare a controlled release of the known-good commit instead.

The code artifact records its source commit but the present setup is not a full automatically versioned data/model release manifest. An older application run with a replaced or differently selected snapshot is not necessarily the exact old application-plus-data state. Retain versioned snapshots and record their identity when releasing.

Rolling application code back does not restore Databricks tables, restore an MLflow alias, or undo inventory transactions. Rolling a model alias back does not change already-materialized forecasts. Recovery must target the component that actually changed, followed by appropriate validation.

## 14. The Azure DevOps dashboard

[PharmaShield | Delivery](https://dev.azure.com/PharmaShield/PharmaShield/_dashboards/dashboard/d09b1056-6fcf-4bad-8c2b-4d4f6a54f052) is the engineering starting page. It has a branded header, application shortcut, native main-branch build history, team members, backend test trends, release controls, collaboration links and runtime context. Its configured refresh interval is five minutes.

Native build/test widgets read Azure DevOps execution results. The explanatory Markdown cards and branding are saved dashboard content, not live Azure billing or Databricks monitoring. The test trend is configured for the pipeline's published `PharmaShield backend` test run title; it is not a new test execution or a replacement for inspecting a failed run.

Refreshing this dashboard does not refresh the supply-chain snapshot, start a warehouse or retrain a model. Azure DevOps access controls govern who sees it; the website still uses its separate application login.

## 15. What changes with real-world data

### 15.1 What would react, and when

| Real-world change | After the appropriate upstream processing and data delivery | What does not happen automatically |
| --- | --- | --- |
| Sales demand rises | New actuals/features and forecasts can increase shortage exposure and surge indicators | Opening a page does not ingest sales, train or reforecast |
| A warehouse receives stock | Updated inventory and regenerated risk outputs can reduce shortages and alter proposed transfers | Updating only one table does not guarantee consistent dependent Gold outputs |
| A supplier starts delivering late | Updated supplier metrics can raise the rule score; planning candidates may change | Website does not cancel contracts or place replacement orders |
| Batches approach expiry | Updated as-of dates and expiry records move eligible lots into urgent buckets | Current historical snapshots do not age using today's wall clock |
| Forecast errors remain high | New actual labels and monitoring can satisfy a reviewed retraining condition | No browser-triggered or application-CI-triggered retraining exists |
| A challenger passes evaluation | An approved operational workflow could promote it and then regenerate outputs | Captured alias promotion alone does not refresh the site's stored predictions |
| A web deployment fails | An owner can restore an earlier tested application release | Current YAML does not auto-roll back |

In snapshot mode, even a completed upstream change remains invisible until exported, attached and deployed. In live mode, the backend can read updated tables after cache expiration, but it still consumes precomputed upstream results and does not create those results itself.

### 15.2 Real-world source contracts

Before replacing synthetic rows, define product/master identifiers, unit conversions, region/warehouse ownership, reliable event times and stock accounting. Distinguish orders, sales, shipments, returns, cancellations, unmet demand, usable stock, reserved stock, quarantine and in-transit replenishment.

Observed sales are not always total demand: stockouts can suppress sales. Feeding only fulfilled sales can teach the model to underpredict genuine demand. Product pack sizes, returns and multiple units also need explicit treatment; matching a column called quantity is insufficient.

Real ingestion would normally connect approved ERP/WMS/order and supplier systems into governed Bronze/Silver/Gold pipelines, with documented incremental processing and data-quality contracts. The current application has no general upload-and-train feature. External surveillance/regulatory feeds and Cold Chain IoT are not implemented in this application; Cold Chain IoT is outside the agreed prototype scope.

### 15.3 Changes needed before operational use

- **Source validation:** required keys, types, ranges, duplicates, calendar completeness, units, referential integrity and arrival/freshness checks. Review original notebook 02 before claiming specific upstream rejection rules; its complete rule set is not captured by the website's row-count panel.
- **Stock planning:** real reservations, service-level objectives, lead-time variability, warehouse-level demand, incoming orders, batch eligibility and stock usable before expiry. Equal allocation and a one-day buffer are prototype assumptions.
- **Transfer feasibility:** enforce transport/transit, regional constraints, receiving capacity and batch rules before proposing executable moves.
- **Supplier assurance:** authenticated qualification documents and business-approved sourcing rules. A boolean prototype flag is not regulatory verification.
- **Model validation:** chronological and horizon-specific evaluation, cold-start handling, calibration under temporal change, actual-label feedback and business loss metrics. Retrain/revalidate for the new population instead of assuming a synthetic-data model transfers unchanged.
- **Serving/version consistency:** record which model and data version produced each forecast. Coordinate model promotion, inference jobs and monitoring; do not mix stale baseline outputs with claims about the newest champion.
- **Individual access:** replace the shared Basic login with reviewed SSO/roles, appropriate access logs and least-privilege data identities. Avoid unnecessary patient-identifiable data.
- **Scale:** server-side aggregation/filtering, pagination, partitioned/incremental data handling and suitable hosting capacity. The current in-memory JSON export and F1 app are prototype architecture, not a tested high-volume deployment.

There are existing row limits. Sales reads can be limited to 50,000, forecast/prediction reads commonly to 10,000, supplier-page reads to 1,000, inventory API detail to 500 displayed records, and the shortage ledger to 100 displayed rows. Service-level filtering can occur after the fetched limit. Therefore large real tables could yield incomplete page totals even when DataOps table counts are larger. The full-row exporter also loads results into memory; it is not a streaming large-dataset exporter. Fix these limitations before scaling, rather than simply increasing limits blindly.

The provenance wording currently identifies the source as synthetic prototype data even in live mode. A real-world transition must update the source contract and provenance implementation truthfully, alongside the actual data integration.

### 15.4 Features that remain future scope

The current AI component is an XGBoost forecasting model, combined with transparent rules and recorded workflow evidence. There is no implemented LLM chat assistant, generative AI copilot or retrieval-augmented generation service in the website.

External CDSCO/IDSP feeds, real regulatory audit integration, advanced supplier disruption prediction, a Digital Twin, multi-agent decision workflows, federated learning and autonomous FinOps remain future scope. Formal model-serving rollout approvals and operational recovery automation would also need additional implementation. Do not present a roadmap item or an architecture label as a deployed capability.

## 16. Joining the team and running locally

### 16.1 Access to request

Ask the owner for individual GitHub repository and Azure DevOps project membership with the permissions needed for your role. Request separate Databricks/Azure permissions only if your work requires them. Do not share the owner's Azure account, cloud password or personal Databricks token. The current site login is separate; individual application SSO remains future work.

A Git clone intentionally contains no protected snapshot or `.env`. Ask the owner through an approved private channel for authorized local data if needed, or use demo mode. Never paste credentials into a pull request, dashboard card or onboarding document.

### 16.2 Local setup

```bash
git clone https://github.com/ajay-gupta-gh/Pharmashield.git
cd Pharmashield
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
```

For an existing checkout, first check whether `.env` already exists. **Copy `.env.example` only when creating a new local configuration**; do not overwrite a working environment file during onboarding. Select `PHARMASHIELD_DATA_MODE=demo` for a no-cloud start. Python 3.12 and Node 22 match the hosted pipeline.

```bash
npm start
```

| Local service | URL |
| --- | --- |
| Frontend | `http://localhost:4175` |
| Backend | `http://localhost:8000` |
| API documentation | `http://localhost:8000/docs` |

Local authentication defaults differ from required hosted authentication. If an authorized snapshot is provided, put it at the configured snapshot path, select snapshot mode and restart the backend. This does not require SQL credentials. Merely starting local development should not start any cloud compute.

### 16.3 Making a change

Create a feature branch, make a focused change, run relevant local checks and open a pull request. The standard checks are:

```bash
npm run test:backend
npm run test:frontend
```

Review changed assumptions and documentation as well as code. A threshold adjustment is a policy/model-behavior change, not a cosmetic UI edit. After merge, main CI runs. A production release is a separate explicit owner-approved action. A website feature PR should not casually rerun notebook 01, overwrite upstream Gold tables or change model aliases.

## 17. Troubleshooting and common questions

| Observation/question | Explanation or first check |
| --- | --- |
| “The site is deployed, so is it querying Databricks now?” | No: the current hosted site reads the delivered snapshot. Deployment location and data-access mode are different concepts. |
| “Why are the dates old?” | The export represents a historical simulation. Check reference date, export time and metadata capture separately. |
| “I changed Databricks but the site is unchanged.” | Complete the approved table/evidence refresh and controlled snapshot delivery. A page refresh does not update the server bundle. |
| “Will editing a notebook in Databricks trigger website CI?” | Not through the current GitHub application pipeline. Upstream notebook lifecycle is separate. |
| “Why does version 3 show verified while model health says Degraded?” | Registry promotion evidence is separate from historical baseline stress-monitoring data. No automatic rewrite/reforecast occurred. |
| “The workflow is SUCCESS—did the interval model pass?” | Execution success and statistical acceptance are separate. The saved recursive coverage gates failed. |
| “The rollback says target 1, but alias is 3.” | The verified rollback happened earlier; the alias observation is from a later capture. |
| “Will three bad readings automatically train from the website?” | No. Notebook 09 checks that condition when the upstream notebook/job is executed. The website displays evidence. |
| “Why is an optional value unavailable?” | The source may lack reservations, business thresholds, source bounds, scenario MAE/RMSE or verifiable evidence. Do not substitute an assumed zero. |
| “Supplier filtering by a region is empty.” | The current supplier export has no supplier-region column. |
| “I received 401.” | Hosted application authentication is required; Azure DevOps sign-in does not supply the separate site login. |
| “I received 422.” | Check calendar dates, date ordering and allowed filter text. Impossible dates and reversed ranges are rejected. |
| “Live mode cannot connect.” | Check approved credentials, network/API access and warehouse state. The connector refuses a stopped warehouse. Do not start it without the applicable compute approval. |
| “I changed the JSON but the local app still shows the old data.” | Snapshot data is loaded at startup; restart the backend. |
| “Deploy is absent from my CI run.” | Expected when production delivery was not explicitly enabled, or for PR/non-main runs. |
| “Production run is waiting.” | Check protected resource authorization and the actual environment approval in Azure DevOps. |
| “A smoke check failed—did Azure restore the old version?” | No automatic restoration exists in the YAML. Inspect the app and perform a controlled known-good release if needed. |

## 18. Repository map and ownership

Links below are relative to this guide and identify the main implementation references.

| Area | Files | Suggested owner |
| --- | --- | --- |
| React routing and query behavior | [App.tsx](../frontend/src/App.tsx), [API client](../frontend/src/lib/api.ts) | Frontend |
| Page layouts and charts | [pages](../frontend/src/pages) | Frontend with analyst review |
| API routes and filter validation | [api.py](../backend/app/routers/api.py) | Backend |
| Data mapping, aggregation and page responses | [data_service.py](../backend/app/services/data_service.py), [column_mapper.py](../backend/app/services/column_mapper.py) | Backend/data |
| Data modes and configuration | [config.py](../backend/app/config.py) | Backend/platform |
| Read-only SQL and warehouse check | [db.py](../backend/app/db.py) | Data/platform |
| Snapshot loading and structural checks | [snapshot.py](../backend/app/snapshot.py) | Backend/data |
| Risk thresholds | [risk_engine.py](../backend/app/services/risk_engine.py) | Analyst/business owner with engineering |
| Planning and historical error bands | [prototype_analytics.py](../backend/app/services/prototype_analytics.py) | Analyst/ML |
| Promotion verification | [governance.py](../backend/app/services/governance.py) | ML/platform |
| Historical rollback corroboration | [rollback_evidence.py](../backend/app/services/rollback_evidence.py) | ML/platform |
| One-time SQL export | [export_snapshot.py](../scripts/export_snapshot.py) | Authorized data operator |
| Management metadata capture | [capture_metadata.py](../scripts/capture_metadata.py) | Authorized ML/platform operator |
| Optional recursive backtest | [validation notebook](../databricks_validation/11_readonly_recursive_backtest.py), [submission helper](../scripts/run_recursive_backtest.py) | ML, with separate compute approval |
| Application authentication and serving | [main.py](../backend/app/main.py), [production startup](../deployment/startup.py) | Backend/platform |
| CI/CD and package integrity | [azure-pipelines.yml](../azure-pipelines.yml), [prepare_release.py](../scripts/prepare_release.py), [smoke_deployment.py](../scripts/smoke_deployment.py) | DevOps/platform |
| Regression coverage | [backend/tests](../backend/tests) | All contributors |

Supporting references: [architecture](architecture.md), [API contract](api.md), [prototype planning and validation evidence](prototype-planning.md), [Azure DevOps operations](azure-devops.md), [deployment](../deployment/README.md), and [27 December hosted audit](qa-audit.md). Where older short descriptions differ from current behavior, follow the actual implementation and dated evidence; for example, `auto` mode does not automatically select live SQL.

Captured source for notebooks 05, 09 and 10 and the saved notebook execution evidence were used to verify the training, retraining and rollback explanations. Those local evidence files and the actual snapshot are intentionally excluded from Git. Do not treat this repository's architectural descriptions as a substitute for reviewing other upstream notebook source before changing its behavior.

## 19. A first-day walkthrough

1. Open the hosted site and read the provenance banner and reference date.
2. On Overview, explain why total network stock does not eliminate regional shortages.
3. On Forecasting, select one medicine/region. Identify history versus forecast, the fixed seven dates, and why estimated bands are below target.
4. On Shortages, explain peak deduplication with the 50/100/150 example.
5. On Inventory, compare Stock balances with Prototype planning. Identify which values are source data, estimated or unknown.
6. On Redistribution, identify a stored proposal and explain why it has not moved any stock.
7. On Expiry and Suppliers, distinguish risk indications from operational/regulatory approval.
8. On DataOps, find the table counts and explain why 100% displayed pass rate is not a comprehensive quality certificate.
9. On MLOps, distinguish baseline validation, stress monitoring, version 3 promotion evidence and the earlier version 2 →1 rollback.
10. Open the Azure DevOps dashboard and a successful pipeline run. Identify Build, protected Deploy, the tested code artifact and the separate snapshot.
11. Run demo mode locally, make a small feature-branch change and observe its PR CI results.

A teammate should finish able to say: **Databricks produces analytical results; the website reads and explains them; Azure DevOps tests and delivers website code with a selected protected snapshot; humans control operational decisions and production delivery.**

## 20. Glossary

| Term | Meaning here |
| --- | --- |
| SKU | A distinct medicine/product identifier |
| Grain | What one row represents, such as medicine–region–day or medicine–warehouse–batch |
| Medallion | Bronze raw, Silver validated and Gold analytical data layers |
| Quarantine | Records isolated by upstream validation |
| Unity Catalog | Databricks catalogue/schema organization and governance for tables/models |
| Delta table | Upstream transactional analytical table; not the same as the exported JSON copy |
| Feature | A model input such as yesterday's quantity |
| Holdout | Later observations kept out of fitting to evaluate a model |
| Recursive forecast | A multi-day forecast feeding earlier predictions into later-day features |
| MLflow run | A tracked experiment with parameters, metrics and artifacts |
| Model version | A registered model artifact identified by version number |
| Alias | A named pointer such as DemoChampion to a model version |
| Champion/challenger | Comparison/current reference versus proposed replacement model in an experiment |
| Coverage | Fraction of evaluated actual outcomes falling inside the diagnostic bands |
| Provenance | Where data/evidence came from and when it was recorded |
| Snapshot | This application's saved table-row export plus attached evidence |
| Advisory | Information requiring human review; not an executed action |
| FEFO | First-expiry-first-out stock review/dispatch principle |
| CI | Automated integration checks for code changes |
| CD | Controlled delivery of a tested application release |
| Artifact | A pipeline-produced package tied to a source commit |
| Secure File | Azure DevOps protected file used to deliver the compressed snapshot |
| WIF | Workload identity federation, used for short-lived pipeline access to Azure |
| Smoke test | A narrow check that basic serving/authentication behavior works |
| Rollback | Restore an earlier state of a particular component; specify model, application or data |
