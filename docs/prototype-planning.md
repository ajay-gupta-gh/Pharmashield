# Prototype estimates and model evidence

The dashboard computes the following estimates locally from the saved Databricks export. Existing source values remain unchanged. These estimates support an advisory prototype; they require review before operational use.

## Inventory planning

Open Inventory Management and select **Prototype planning**. Stock balances remain available in the adjacent tab.

For each medicine and region, the planner requires seven complete forecast days immediately after the snapshot reference date. It allocates average daily regional demand equally among warehouses holding that medicine, including warehouses with zero stock. Multiple batches in one warehouse are combined before allocation. Warehouse filtering happens after allocation, so selecting one warehouse cannot change its demand estimate.

- Suggested safety stock is one allocated forecast day, rounded up. This matches the buffer rule in the existing `07_inventory_optimization` notebook.
- Estimated gross cover equals total on-hand warehouse stock divided by allocated average daily demand. Zero demand produces a descriptive state rather than infinite cover.
- A supplier candidate must have a qualifying prototype flag and a valid lead time/on-time rate for the medicine. Candidates are ranked by highest on-time rate, then shortest lead time and supplier ID. A candidate is not an assigned supplier or regulatory approval.
- Suggested reorder point equals allocated daily demand multiplied by candidate lead time plus the one-day buffer, rounded up. This extrapolates the seven-day average through the planning period.
- Replenishment review is suggested when gross stock is below that reorder point. Reservations remain unknown when absent; no zero-reservation assumption is made. Gross cover can overstate usable cover.

The current export produces 120 estimated warehouse positions and 23 replenishment review candidates under these assumptions.

## Historical forecast error bands

These optional bands appear as **Est. Lower** and **Est. Upper**. The API preserves absent source `lower_bound` and `upper_bound` values as null and supplies separate `estimated_lower_bound` and `estimated_upper_bound` fields.

The calculation selects the same medicine–region pairs as the displayed forecast, aggregates stored actuals and predictions by date, and rejects incomplete or duplicate date/series observations. It requires at least 40 complete historical dates. The first chronological half calibrates a symmetric absolute-error radius using the order statistic at `ceil((n + 1) × 0.90)`; the later half measures historical coverage without changing the calibrated radius. The nonnegative lower limit is clipped at zero. Bounds round outward.

For all medicines and regions, the saved data provides 36 calibration days from 2025-10-21 to 2025-11-25 and 36 evaluation days from 2025-11-26 to 2025-12-31. Observed aggregate coverage is **75% against a 90% target**. The dashboard warns when a selection falls below target. Coverage changes with the selected aggregation and must not be inferred by summing individual-series coverage percentages.

These are historical one-step error diagnostics applied as prototype bands. They do not establish coverage for the seven-day recursive forecast or for shifted demand. The time-series caveat follows the distinction between exchangeable and sequential data in [MAPIE's algorithm guidance](https://mapie.readthedocs.io/en/stable/content/getting-started/choosing-algorithm/). Validated recursive forecast intervals remain an upstream modelling requirement.

An additional read-only validation notebook is prepared at `databricks_validation/11_readonly_recursive_backtest.py`. It loads the same baseline model version, performs actual recursive predictions at historical rolling origins, and evaluates each of the seven horizons separately. Evaluation origins are separated from calibration origins until their calibration labels are available, preventing future-label leakage. Overlapping origins remain dependent, so passing empirical gates would not establish distribution-free coverage.

`scripts/run_recursive_backtest.py --allow-cloud` requires explicit compute approval before uploading a uniquely named notebook and submitting a single Standard-mode serverless run. It sets a 600-second timeout, zero automatic retries, and an idempotency token recorded in ignored local evidence. The recorded run can be inspected with `--status`; a confirmed run cannot be submitted again. After a successful execution, `--status --attach-report` atomically adds its validation output to the local snapshot, even when statistical coverage gates fail. Run completion and coverage validity are separate results.

The user approved one run, which completed successfully as run **96391358609760**, task run **507963124878451**. It evaluated 60 medicine–region pairs using baseline version 1, with 33 calibration origins and 27–33 later evaluation origins per horizon. All seven coverage gates failed at the 90% target:

| Horizon | Observed coverage | Aggregate WAPE |
| --- | --- | --- |
| Day 1 | 78.79% | 1.93% |
| Day 2 | 68.75% | 2.27% |
| Day 3 | 64.52% | 2.60% |
| Day 4 | 56.67% | 3.00% |
| Day 5 | 58.62% | 3.37% |
| Day 6 | 50.00% | 3.85% |
| Day 7 | 40.74% | 4.27% |

Aggregate WAPE measures error in the total across series; it is not directly comparable to the per-series WAPE used in model training. These results justify keeping the bands labelled as prototype diagnostics. Improving interval calibration under temporal drift requires another reviewed modelling change and fresh evaluation, rather than increasing band width after inspecting this evaluation set.

## Registry evidence and historical rollback

The existing version 3 MLflow run records comparison-model WAPE 16.6510%, challenger WAPE 11.6078%, relative improvement 30.2880%, and validation tag PASSED. The registry's DemoChampion alias points to version 3, with DemoPrevious pointing to version 1. Promotion verification requires all of the following captured evidence:

- A READY model version with a matching FINISHED MLflow run.
- Challenger WAPE at most 12% and computed relative improvement at least 5%.
- The PASSED validation tag.
- A successful retrain_model task whose job ID and task run ID match the MLflow tags, within a successful parent workflow run.
- Matching registry model identity, version, alias, and metadata capture timestamp.

The captured records satisfy these checks. Forecast and monitoring tables still contain baseline version 1 outputs; the new verification does not replace historical stress results or regenerate forecasts.

The historical rollback row reports version 2 to version 1. A read-only JUPYTER export of the existing rollback notebook provides persisted execution output and timing. Its restore cell completed at 2026-12-25T11:27:36.796Z, printed successful rollback with restored-version readback 1, and includes the alias readback assertion. The audit cell ran from 11:27:48.075Z to 11:27:52.571Z and displayed the same alias, versions, reason, status, and event timestamp as the saved audit row at 11:27:48.117610 UTC.

The dashboard now marks this as **Verified historical notebook execution**. Verification rejects missing/error execution records, wrong alias/version readback, missing readback assertion, mismatched audit fields, and inconsistent event timing. The later registry alias observation points to version 3 and remains separately labelled. Existing notebooks, tables, aliases, and models were preserved.

## Refreshing evidence and tables

From the project root, refresh registry and workflow metadata with:

```bash
npm run capture:metadata
```

This makes GET requests to the workspace's management APIs, including [model versions](https://docs.databricks.com/api/uc-registered-models/v1/model-version) and the [registered model with aliases](https://docs.databricks.com/api/uc-registered-models/v1/registered-model). It does not start compute, execute notebooks or SQL, or change models. It atomically updates only metadata in the saved snapshot and preserves table rows and their original export timestamp. Failure preserves the previous snapshot. Restart the backend after capturing metadata.

Use `npm run capture:metadata -- --include-rollback` to also correlate saved rollback notebook output with existing audit rows. This reads notebook results without rerunning the notebook. If those historical outputs are missing or contradictory, the event remains unverified.

Refreshing all table rows remains a separate compute operation. After explicit cost approval and manually starting the existing warehouse:

```bash
npm run export:snapshot -- --allow-cloud
npm run capture:metadata -- --include-rollback
```

The table exporter creates a fresh bundle; run metadata capture afterward to attach a fresh independent registry observation. Stop the warehouse after the approved export. Rebuild and redeploy the snapshot package to update the hosted dashboard. No recurring polling or scheduled warehouse starts are configured.
