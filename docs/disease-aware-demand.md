# Disease-aware medicine demand

The separate research page at `/disease-demand` combines sourced outbreak observations with an isolated synthetic-sales experiment. The original forecasting tables, Databricks notebooks, registered versions and aliases are unchanged. Visiting the page reads a packaged artifact; it starts no compute and calls no AI provider.

## Data provenance

| Component | Origin | Limit |
| --- | --- | --- |
| Outbreak observations | Official IDSP/NCDC 2025 weekly PDFs | Reported events, not complete city incidence |
| Generic medicine names | Verified in CDSCO NLEM 2022, with page references | Name list, not treatment advice |
| DEMO SKU assignments | Fictional association of public names with generated series | No real company SKU master or clinical mapping |
| Sales quantities | Existing generated PharmaShield sales, reused under isolated DEMO IDs | Synthetic units, not real sales/patients |
| Predictions/metrics | Local XGBoost research fits | Simulation evidence, not validated outbreak impact |

The public-source search did not identify a verified, reusable **daily × medicine SKU × city** company-sales dataset aligned with these regions and dates. Annual disclosures have different aggregation; unverified community CSVs are not accepted as company evidence. This describes the checked sources, not all possible datasets. Real sales need permissions, unit definitions, geography and timestamp review before replacing the synthetic target.

Sources: [IDSP report index](https://idsp.mohfw.gov.in/index4.php?lang=1&level=0&lid=3689&linkid=406), [CDSCO NLEM 2022](https://cdsco.gov.in/opencms/resources/UploadCDSCOWeb/2018/UploadConsumer/nlem2022.pdf), [example company annual disclosure](https://nsearchives.nseindia.com/annual_reports/AR_27560_MEDPLUS_2024_2025_A_21082025222353.pdf).

## Extracted footprint

The extraction reviewed **39 PDFs, covering 37 unique reporting weeks in 2025**, and conservatively matched three unique events:

| Region scope | Event | Cases | Source |
| --- | --- | ---: | --- |
| Mumbai City + Suburban, excluding Thane/wider metro | Acute diarrhoeal disease, `MH/MBS/2025/16/691` | 17 | [W16, p13](https://idsp.mohfw.gov.in/WriteReadData/l892s/16111524191749201952.pdf#page=13) |
| Hyderabad district, excluding Rangareddy/Medchal-Malkajgiri | Food poisoning, `TL/HYD/2025/23/989` | 92 | [W23, p13](https://idsp.mohfw.gov.in/WriteReadData/l892s/97741154541754032704.pdf#page=13) |
| Bengaluru Urban/BBMP, excluding Bengaluru Rural | Acute diarrhoeal disease, `KN/BEN/2025/48/2131` | 26 | [W48, p7](https://idsp.mohfw.gov.in/WriteReadData/l892s/89531768051768972281.pdf#page=7) |

This is not a comprehensive city outbreak inventory. A district mentioned as a laboratory or travel destination is not the outbreak district. Event IDs, state/district, numeric cells and dates must validate; ambiguous candidate rows are quarantined. Personal details and clinical narratives are not shipped.

**Missing reports/mentions remain unknown. No synthetic outbreaks or patient counts are generated.** The history chart uses nulls without matched events and separately records document coverage. Repeated event IDs are revisions, not new outbreaks. The chart uses first extracted observations; the event ledger shows latest extracted revisions. Requested illnesses without matched records, including TB/chickenpox/avian influenza, show insufficient data. Heat-related illness is not classified as infectious disease.

## Models and temporal controls

Sixteen public-name examples are assigned to 16 existing synthetic series per region, making 48 series. From 365 dates in 2025, dropping the first seven lag days leaves **17,184 rows**. Assignments are recorded; original MED IDs are not renamed in the source snapshot.

- Sales-only comparator: medicine/region one-hot identifiers, lag 1, lag 7, preceding-seven-day mean, month and weekday.
- Challenger per observed illness: same features plus log1p reported-case proxies over seven/28 days, recent unique reported-event count and prior-report flag.
- Proxies concern extracted observations, not community incidence. A zero proxy means no eligible observation, not no disease.
- Both use XGBoost regression: 150 trees, depth 4, learning rate .05, seed 42, two local CPU workers; negative predictions clip to zero.
- Seven fixed, nonoverlapping historical origins, spaced 28 days apart, evaluate seven recursively predicted days. Future actual sales never enter prediction lags.
- Final origin is **2025-12-31**, forecasting **2026-01-01 to 2026-01-07**. These are historical simulation dates, not next week's real forecast.
- Three final models exist in this separate experiment: comparator plus two illness-context challengers. Including rolling-origin fits, 24 fits ran. These are not new Unity Catalog v1/v2/v3 versions.
- Final weights are saved under ignored `local_evidence/disease-models`; library versions and weight hashes are recorded. The website receives precomputed outputs, not a training service.

Availability is assumed no earlier than max(PDF creation date, report-week end plus seven days, district report date). **PDF creation does not prove public publication**; historical public publication timestamps are unverified, so this is not a certified point-in-time production backtest. Features for day `t` use only revisions available by `t−1`; later revisions cannot update earlier features. Each recursive origin freezes new report knowledge, allowing windows to decay.

Bengaluru's report is assumed available **2026-01-13**, after the forecast origin. It appears in retrospective history but is deliberately excluded from that origin's disease-context forecast.

## Recorded results

| Model/context, all three regions | WAPE on synthetic targets |
| --- | ---: |
| Sales-only | 8.1623% |
| Acute-diarrhoeal context | 8.1395% |
| Food-poisoning context | 8.1589% |

Relative improvements are about **0.279%** and **0.042%**, below the existing prototype's **5% material-improvement gate**. Sales-only remains the experiment reference. No model is production ready or promoted, regardless of small numerical differences. There is no statistical-significance or real-world benefit claim.

There are 16 and 112 exposed evaluation rows respectively: these are **SKU/day observations, not independent outbreaks**. Most regional windows have no exposures. Synthetic labels and sparse support prevent real outbreak-effect validation. WAPE is total absolute error divided by absolute actual volume; zero volume means unavailable. Prediction intervals are not calibrated.

## Reproduce locally

Optional research libraries are separate from App Service dependencies:

```bash
python3 -m venv .venv
.venv/bin/pip install -r scripts/requirements-disease.txt
# macOS XGBoost also requires libomp (OpenMP runtime).
.venv/bin/python scripts/fetch_disease_sources.py --year 2025
.venv/bin/python scripts/import_idsp_outbreaks.py \
  --manifest local_evidence/disease-source-pdfs/download-manifest.json \
  --year 2025 --output backend/app/data/idsp_outbreaks.json
.venv/bin/python scripts/train_disease_demand.py
```

The source index can change. `--refresh` refetches cached documents; review geography, exclusions, source dates, hashes and parsed rows before accepting a new bundle. Do not repeatedly tune against inspected evaluation windows and call them untouched tests. None of these scripts starts Azure compute or writes a registered-model alias.

Deployment explicitly allowlists `idsp_outbreaks.json`, `disease_medicines.json` and `disease_model.json`. Model/outbreak/catalogue signatures and active snapshot sales must agree; otherwise forecasts disable with a retraining notice. Live mode does not trigger SQL reads for this page. A refreshed source drop requires local retraining and a normal tested release, not merely browser refresh.

`GET /api/disease-demand` validates region/disease/DEMO SKU filters and uses existing dashboard authentication. Tests cover future reports/revisions, recursive freezing, null versus zero, missing assets, filters, auth, stale signatures, source facts, finite outputs, no live SQL and no model promotion.
