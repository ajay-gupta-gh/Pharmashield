import importlib.util
from datetime import date, timedelta
from pathlib import Path


def module():
    path = Path(__file__).resolve().parents[2] / "databricks_validation/11_readonly_recursive_backtest.py"
    spec = importlib.util.spec_from_file_location("readonly_backtest", path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def test_recursive_backtest_never_uses_future_actuals_as_lags():
    backtest = module()
    origin = date(2025, 11, 1)
    history = [(origin - timedelta(days=offset), 10) for offset in range(7)]
    history.extend([(origin + timedelta(days=1), 9999), (origin + timedelta(days=2), 9999)])
    seen = []
    def predict(features):
        seen.append(features[0])
        return [features[0]["lag_1"] + 1]
    rows = backtest.recursive_predictions(predict, {("A", "Mumbai"): history}, origin, horizon=2)
    assert [row["predicted_demand"] for row in rows] == [11, 12]
    assert seen[1]["lag_1"] == 11
    assert seen[1]["rolling_avg_7"] == 71 / 7
    assert seen[0]["day_of_week"] == 1  # Sunday, matching the deployed feature convention.


def test_recursive_horizon_gate_reports_failed_coverage_without_tuning_radius():
    rows = [{"horizon_day": step, "origin_date": (date(2025, 1, 1) + timedelta(days=day)).isoformat(),
             "actual": 100 if day < 30 else 1000, "predicted": 100}
            for step in range(1, 8) for day in range(60)]
    results = module().evaluate_by_horizon(rows)
    assert len(results) == 7
    assert all(row["status"] == "BELOW_TARGET" and row["coverage_pct"] == 0 and row["radius_units"] == 0 for row in results)
    assert all(row["calibration_latest_label_date"] <= row["evaluation_start"] for row in results)
