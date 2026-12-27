# Databricks notebook source
# MAGIC %pip install xgboost

# COMMAND ----------

"""Optional read-only validation of baseline v1's actual recursive forecast.

Requires approved Databricks compute. Does not write tables, log MLflow runs,
register models, change aliases, or execute any existing project notebook.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import date, timedelta


def recursive_predictions(predict_batch, histories, origin, horizon=7):
    """Use only observations up to origin and recursive predictions afterward."""
    working = {}
    for pair, observations in histories.items():
        eligible = sorted((day, float(value)) for day, value in observations if day <= origin)
        if len(eligible) < 7 or eligible[-1][0] != origin:
            raise ValueError("Every series needs at least seven observed days ending at the origin")
        recent_days = [day for day, _ in eligible[-7:]]
        if recent_days != [origin - timedelta(days=offset) for offset in range(6, -1, -1)]:
            raise ValueError("Missing or duplicate dates in the lag window")
        working[pair] = [value for _, value in eligible]
    output = []
    for step in range(1, horizon + 1):
        target = origin + timedelta(days=step)
        pairs = sorted(working)
        features = [{"medicine_id": med, "region": region,
                     "lag_1": working[(med, region)][-1], "lag_7": working[(med, region)][-7],
                     "rolling_avg_7": sum(working[(med, region)][-7:]) / 7,
                     "month": target.month, "day_of_week": ((target.weekday() + 1) % 7) + 1}
                    for med, region in pairs]
        predicted = list(predict_batch(features))
        if len(predicted) != len(pairs):
            raise ValueError("Model prediction count differs from the feature batch")
        for pair, value in zip(pairs, predicted):
            if not math.isfinite(float(value)):
                raise ValueError("Model returned a nonfinite prediction")
            prediction = int(round(max(0, float(value))))
            working[pair].append(prediction)
            output.append({"medicine_id": pair[0], "region": pair[1], "forecast_date": target.isoformat(),
                           "horizon_day": step, "predicted_demand": prediction})
    return output


def evaluate_by_horizon(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["horizon_day"]].append(row)
    results = []
    for step, series in sorted(grouped.items()):
        series.sort(key=lambda row: row["origin_date"])
        calibration, evaluation = series[:len(series) // 2], series[len(series) // 2:]
        if calibration:
            latest_calibration_label = date.fromisoformat(calibration[-1]["origin_date"]) + timedelta(days=step)
            evaluation = [row for row in evaluation if date.fromisoformat(row["origin_date"]) >= latest_calibration_label]
        if len(calibration) < 20 or len(evaluation) < 20:
            results.append({"horizon_day": step, "status": "INSUFFICIENT_DATA"})
            continue
        errors = sorted(abs(row["actual"] - row["predicted"]) for row in calibration)
        radius = errors[math.ceil((len(errors) + 1) * .90) - 1]
        coverage = sum(abs(row["actual"] - row["predicted"]) <= radius for row in evaluation) / len(evaluation) * 100
        denominator = sum(abs(row["actual"]) for row in evaluation)
        results.append({"horizon_day": step, "status": "PASSED" if coverage >= 90 else "BELOW_TARGET",
                        "calibration_origins": len(calibration), "evaluation_origins": len(evaluation),
                        "calibration_end": calibration[-1]["origin_date"], "evaluation_start": evaluation[0]["origin_date"],
                        "calibration_latest_label_date": latest_calibration_label.isoformat(),
                        "radius_units": radius, "coverage_pct": coverage,
                        "wape_pct": sum(abs(row["actual"] - row["predicted"]) for row in evaluation) / denominator * 100 if denominator else None})
    return results


def main(spark_session):
    import pandas as pd
    import mlflow
    import mlflow.sklearn
    mlflow.set_registry_uri("databricks-uc")
    # Same immutable model version used by the existing forecasting notebook.
    model_uri = "models:/pharmashield.ml.demand_forecast/1"
    model = mlflow.sklearn.load_model(model_uri)
    sales = spark_session.read.table("pharmashield.silver.sales").select("medicine_id", "region", "sales_date", "quantity").collect()
    prediction_dates = spark_session.read.table("pharmashield.gold.model_predictions").select("sales_date").distinct().collect()
    forecast_pairs = spark_session.read.table("pharmashield.gold.demand_forecasts").select("medicine_id", "region").distinct().collect()
    pairs = {(row["medicine_id"], row["region"]) for row in forecast_pairs}
    histories, actuals = defaultdict(list), {}
    for row in sales:
        pair = (row["medicine_id"], row["region"])
        if pair not in pairs:
            continue
        day = date.fromisoformat(str(row["sales_date"])[:10])
        key = (pair, day)
        if key in actuals or not math.isfinite(float(row["quantity"])) or row["quantity"] < 0:
            raise ValueError("Duplicate or invalid historical observation")
        actuals[key] = float(row["quantity"])
        histories[pair].append((day, actuals[key]))
    if set(histories) != pairs or not prediction_dates:
        raise ValueError("Missing series or baseline holdout provenance")
    first_holdout = min(date.fromisoformat(str(row["sales_date"])[:10]) for row in prediction_dates)
    final_date = min(max(day for day, _ in series) for series in histories.values())
    origin = first_holdout - timedelta(days=1)
    aggregate = []
    while origin + timedelta(days=7) <= final_date:
        rows = recursive_predictions(lambda features: model.predict(pd.DataFrame(features)), histories, origin)
        totals = defaultdict(lambda: [0.0, 0.0])
        for row in rows:
            target = date.fromisoformat(row["forecast_date"])
            pair = (row["medicine_id"], row["region"])
            if (pair, target) not in actuals:
                raise ValueError("Missing future actual in the retrospective validation window")
            totals[row["horizon_day"]][0] += actuals[(pair, target)]
            totals[row["horizon_day"]][1] += row["predicted_demand"]
        aggregate.extend({"origin_date": origin.isoformat(), "horizon_day": step, "actual": values[0], "predicted": values[1]} for step, values in sorted(totals.items()))
        origin += timedelta(days=1)
    horizon_results = evaluate_by_horizon(aggregate)
    return {"model_uri": model_uri, "series_count": len(pairs), "reference_date": final_date.isoformat(),
            "kind": "readonly_recursive_backtest", "target_coverage_pct": 90,
            "gates_passed": len(horizon_results) == 7 and all(row["status"] == "PASSED" for row in horizon_results),
            "horizons": horizon_results,
            "limitations": "Overlapping rolling origins are dependent; these empirical coverage results are not a distribution-free guarantee or a clinical validation."}


if __name__ == "__main__":
    report = main(spark)
    print(json.dumps(report, allow_nan=False))
    dbutils.notebook.exit(json.dumps(report, allow_nan=False))
