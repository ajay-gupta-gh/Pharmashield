"""Dependency-free helpers shared by offline training, API validation and tests."""
from __future__ import annotations

import hashlib
import json
import math
from datetime import date, timedelta

REGIONS = ("Mumbai", "Hyderabad", "Bengaluru")


def signature(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def asof_events(observations, cutoff, region=None, disease=None):
    """Latest known revision per outbreak ID; future revisions never enter history."""
    chosen = {}
    for row in observations:
        if row["assumed_available_at"] > cutoff: continue
        if region and row["region"] != region: continue
        if disease and row["disease"] != disease: continue
        old = chosen.get(row["event_id"])
        if old is None or (row["assumed_available_at"], row["report_week_end"]) > (old["assumed_available_at"], old["report_week_end"]):
            chosen[row["event_id"]] = row
    return list(chosen.values())


def report_features(observations, target_date, region, disease, knowledge_cutoff=None):
    """Reporting proxies, not incidence. t-1 cutoff; no new future reports assumed."""
    previous = (date.fromisoformat(target_date) - timedelta(days=1)).isoformat()
    cutoff = min(previous, knowledge_cutoff) if knowledge_cutoff else previous
    rows = asof_events(observations, cutoff, region, disease)
    first = {}
    for row in observations:
        if row["region"] == region and row["disease"] == disease:
            first[row["event_id"]] = min(first.get(row["event_id"], row["assumed_available_at"]), row["assumed_available_at"])
    recent7, recent28 = [], []
    target = date.fromisoformat(target_date)
    for row in rows:
        age = (target - date.fromisoformat(first[row["event_id"]])).days
        if 1 <= age <= 28: recent28.append(row)
        if 1 <= age <= 7: recent7.append(row)
    return [math.log1p(sum(r["reported_cases"] for r in recent7)),
            math.log1p(sum(r["reported_cases"] for r in recent28)), len(recent28),
            int(bool(rows))]


def demand_metrics(actual, predicted):
    if not actual: return {"wape": None, "mae": None, "rmse": None, "rows": 0}
    errors = [abs(a-p) for a,p in zip(actual,predicted)]
    denominator = sum(abs(v) for v in actual)
    return {"wape": round(100*sum(errors)/denominator, 4) if denominator else None,
            "mae": round(sum(errors)/len(errors), 4),
            "rmse": round(math.sqrt(sum(e*e for e in errors)/len(errors)), 4), "rows": len(actual)}
