"""Local advisory estimates. Source measurements are never overwritten."""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Dict, List, Optional


def finite_number(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (ValueError, TypeError):
        return None


def estimate_error_bands(predictions: List[Dict[str, Any]], forecasts: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Calibrate at the displayed aggregation level using a chronological split.

    This is an empirical diagnostic based on stored one-step predictions. It
    deliberately makes no conformal coverage claim for recursive forecasts.
    """
    result: Dict[str, Any] = {
        "status": "insufficient_data", "kind": "prototype_residual_band", "target_coverage_pct": 90,
        "note": "Historical error bands use stored single-step predictions. Coverage for the future recursive forecast is unverified, especially under demand drift.",
        "bands": {},
    }
    if not forecasts:
        return result
    pairs = {(row.get("medicine_id"), row.get("region")) for row in forecasts}
    if any(not med or not region for med, region in pairs):
        return result
    future_dates = sorted({str(row["forecast_date"])[:10] for row in forecasts if row.get("forecast_date")})
    if not future_dates:
        return result
    future_pairs: Dict[str, set] = defaultdict(set)
    for row in forecasts:
        day = str(row.get("forecast_date") or "")[:10]
        pair = (row.get("medicine_id"), row.get("region"))
        if pair in future_pairs[day]:
            return result
        future_pairs[day].add(pair)
    if any(group != pairs for group in future_pairs.values()):
        return result
    daily: Dict[str, Dict[Any, Any]] = defaultdict(dict)
    invalid_dates = set()
    for row in predictions:
        pair = (row.get("medicine_id"), row.get("region"))
        day = str(row.get("date") or "")[:10]
        if pair not in pairs or not day or day >= future_dates[0]:
            continue
        actual, predicted = finite_number(row.get("actual")), finite_number(row.get("predicted"))
        if actual is None or predicted is None or actual < 0 or predicted < 0 or pair in daily[day]:
            invalid_dates.add(day)
            continue
        daily[day][pair] = (actual, predicted)
    complete = [
        (day, sum(actual for actual, _ in rows.values()), sum(predicted for _, predicted in rows.values()))
        for day, rows in sorted(daily.items()) if day not in invalid_dates and set(rows) == pairs
    ]
    # At least 20 calibration days and 20 untouched evaluation days.
    if len(complete) < 40:
        result["complete_history_days"] = len(complete)
        return result
    calibration, evaluation = complete[:len(complete) // 2], complete[len(complete) // 2:]
    errors = sorted(abs(actual - predicted) for _, actual, predicted in calibration)
    rank = math.ceil((len(errors) + 1) * 0.9)
    radius = errors[min(rank, len(errors)) - 1]
    covered = sum(abs(actual - predicted) <= radius for _, actual, predicted in evaluation)
    forecast_totals: Dict[str, float] = defaultdict(float)
    for row in forecasts:
        prediction = finite_number(row.get("predicted_demand"))
        if prediction is None or prediction < 0 or not row.get("forecast_date"):
            return result
        forecast_totals[str(row["forecast_date"])[:10]] += prediction
    result.update(
        status="available", radius_units=round(radius, 3),
        calibration_start=calibration[0][0], calibration_end=calibration[-1][0], calibration_days=len(calibration),
        evaluation_start=evaluation[0][0], evaluation_end=evaluation[-1][0], evaluation_days=len(evaluation),
        historical_coverage_pct=round(covered / len(evaluation) * 100, 2),
        aggregation_pairs=len(pairs),
        bands={day: {
            "estimated_lower_bound": math.floor(max(0.0, value - radius) * 10) / 10,
            "estimated_upper_bound": math.ceil((value + radius) * 10) / 10,
        } for day, value in forecast_totals.items()},
    )
    return result


def build_inventory_plan(inventory: List[Dict[str, Any]], forecasts: List[Dict[str, Any]],
                         suppliers: List[Dict[str, Any]], reference_date: Optional[str]) -> Dict[str, Any]:
    """Equal warehouse demand allocation; one-day buffer mirrors notebook 07.

    Gross cover ignores unknown reservations explicitly. Supplier candidates are
    suggestions from qualified SKU supplier records, never assigned contracts.
    """
    assumptions = [
        "Regional seven-day forecast demand is split equally among warehouses holding the SKU, including zero-stock positions.",
        "Suggested safety stock is one allocated forecast day, matching the existing optimization notebook's buffer rule.",
        "Reorder point assumes constant average demand through candidate supplier lead time plus the one-day buffer.",
        "Gross days of cover uses on-hand stock. Unknown reservations are not assumed to be zero.",
        "Supplier candidates use prototype qualification flags, highest on-time rate, then shortest lead time. Contracts and regulatory approval are unverified.",
    ]
    result: Dict[str, Any] = {"kind": "prototype_estimate", "assumptions": assumptions, "buffer_days": 1,
                              "positions": [], "positions_estimated": 0, "reorder_candidates": 0, "low_buffer_positions": 0}
    if not reference_date:
        return result
    try:
        reference = date.fromisoformat(reference_date[:10])
    except ValueError:
        return result
    expected = {(reference + timedelta(days=day)).isoformat() for day in range(1, 8)}
    demand: Dict[Any, Dict[str, float]] = defaultdict(dict)
    invalid_pairs = set()
    for row in forecasts:
        pair = (row.get("medicine_id"), row.get("region"))
        day = str(row.get("forecast_date") or "")[:10]
        value = finite_number(row.get("predicted_demand"))
        if value is None or value < 0 or day in demand[pair]:
            invalid_pairs.add(pair)
        else:
            demand[pair][day] = value
    stock: Dict[Any, Dict[str, Any]] = {}
    warehouses: Dict[Any, set] = defaultdict(set)
    for row in inventory:
        snapshot_date = str(row.get("snapshot_date") or "")[:10]
        if snapshot_date and snapshot_date != reference.isoformat():
            continue
        med, region, wh = row.get("medicine_id"), row.get("region"), row.get("warehouse_id")
        value = finite_number(row.get("available_stock"))
        if not med or not region or not wh or wh == "Aggregate" or value is None or value < 0:
            continue
        key = (med, region, wh)
        position = stock.setdefault(key, {"medicine_id": med, "region": region, "warehouse_id": wh, "gross_stock": 0.0})
        position["gross_stock"] += value
        warehouses[(med, region)].add(wh)
    candidates: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in suppliers:
        qualified = str(row.get("qualified", "")).strip().lower() in {"true", "qualified", "approved"}
        lead, rate = finite_number(row.get("lead_time_days")), finite_number(row.get("on_time_delivery_rate"))
        if not qualified or not row.get("supplier_id") or lead is None or lead < 0 or rate is None:
            continue
        rate = rate * 100 if 0 <= rate <= 1 else rate
        if not 0 <= rate <= 100:
            continue
        candidates[str(row.get("medicine_id"))].append({"supplier_id": str(row["supplier_id"]), "lead_time_days": lead, "on_time_rate_pct": rate})
    for key, position in sorted(stock.items()):
        med, region, _ = key
        pair = (med, region)
        if pair in invalid_pairs or set(demand[pair]) != expected:
            continue
        daily = sum(demand[pair].values()) / 7 / len(warehouses[pair])
        options = sorted(candidates.get(med, []), key=lambda row: (-row["on_time_rate_pct"], row["lead_time_days"], row["supplier_id"]))
        candidate = options[0] if options else None
        cover = position["gross_stock"] / daily if daily > 0 else None
        safety = math.ceil(daily)
        reorder_point = math.ceil(daily * (candidate["lead_time_days"] + 1)) if candidate else None
        needs_reorder = position["gross_stock"] < reorder_point if reorder_point is not None else None
        result["positions"].append({**position, "estimated_daily_demand": round(daily, 3),
                                    "suggested_safety_stock": safety, "estimated_gross_days_of_cover": round(cover, 2) if cover is not None else None,
                                    "suggested_reorder_point": reorder_point, "candidate_supplier": candidate, "reorder_suggested": needs_reorder,
                                    "status": "No forecast demand" if daily == 0 else "Review replenishment" if needs_reorder else "Within prototype buffer" if candidate else "Supplier evidence pending"})
    result["positions_estimated"] = len(result["positions"])
    result["reorder_candidates"] = sum(row["reorder_suggested"] is True for row in result["positions"])
    result["low_buffer_positions"] = sum(row["gross_stock"] < row["suggested_safety_stock"] for row in result["positions"])
    return result
