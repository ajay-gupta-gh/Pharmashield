from __future__ import annotations

from typing import Any, Dict, List, Optional

# Transparent, documented rule thresholds (advisory only)
SUPPLIER_RULES = [
    {
        "rule_id": "SUP-R1",
        "name": "Lead Time Risk",
        "condition": "lead_time_days >= 14 -> High; 10-13 -> Medium; < 10 -> Low",
        "type": "Rule-based operational indicator",
    },
    {
        "rule_id": "SUP-R2",
        "name": "On-Time Delivery Risk",
        "condition": "on_time_rate < 0.85 (85%) -> High; 0.85-0.91 -> Medium; >= 0.92 -> Low",
        "type": "Rule-based operational indicator",
    },
    {
        "rule_id": "SUP-R3",
        "name": "Qualification Flag",
        "condition": "Any non-Qualified status adds one severity tier (capped at High)",
        "type": "Prototype metadata only (not regulatory audit evidence)",
    },
]


def normalize_rate(value: Optional[float]) -> Optional[float]:
    """Normalize a rate expressed either as 0..1 or 0..100 to 0..100 percentage."""
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if 0.0 <= num <= 1.0:
        return round(num * 100.0, 2)
    return round(num, 2)


def classify_shortage_severity(
    shortage_qty: Optional[float],
    days_until_shortage: Optional[int] = None,
    raw_severity: Optional[str] = None,
) -> str:
    if raw_severity:
        low = str(raw_severity).strip().lower()
        if any(k in low for k in ("crit", "severe")):
            return "Critical"
        if "high" in low:
            return "High"
        if any(k in low for k in ("med", "mod", "warn")):
            return "Medium"
        if any(k in low for k in ("low", "min", "ok", "none")):
            return "Low"

    qty = float(shortage_qty or 0)
    if qty <= 0:
        return "Low"
    if (days_until_shortage is not None and days_until_shortage <= 2) or qty >= 400:
        return "Critical"
    if (days_until_shortage is not None and days_until_shortage <= 4) or qty >= 200:
        return "High"
    if qty >= 75:
        return "Medium"
    return "Low"


def classify_expiry_severity(days_to_expiry: Optional[int], raw_severity: Optional[str] = None) -> str:
    if raw_severity:
        low = str(raw_severity).strip().lower()
        if "crit" in low:
            return "Critical"
        if "high" in low:
            return "High"
        if any(k in low for k in ("med", "mod")):
            return "Medium"
        if "low" in low:
            return "Low"
    if days_to_expiry is None:
        return "Unknown"
    if days_to_expiry <= 30:
        return "Critical"
    if days_to_expiry <= 60:
        return "High"
    if days_to_expiry <= 90:
        return "Medium"
    return "Low"


def evaluate_supplier_risk(
    lead_time_days: Optional[float],
    on_time_rate_pct: Optional[float],
    qualification_status: Optional[str],
) -> Dict[str, Any]:
    """Transparent rule-based supplier reliability assessment."""
    reasons: List[str] = []
    score = 0

    if lead_time_days is not None:
        if lead_time_days >= 14:
            score += 2
            reasons.append(f"Lead time {lead_time_days:.0f} days (>= 14d threshold)")
        elif lead_time_days >= 10:
            score += 1
            reasons.append(f"Lead time {lead_time_days:.0f} days (10-13d watch range)")

    if on_time_rate_pct is not None:
        if on_time_rate_pct < 85.0:
            score += 2
            reasons.append(f"On-time delivery {on_time_rate_pct:.1f}% (< 85% threshold)")
        elif on_time_rate_pct < 92.0:
            score += 1
            reasons.append(f"On-time delivery {on_time_rate_pct:.1f}% (85-91% watch range)")

    qual_norm = (qualification_status or "").strip().lower()
    if qual_norm and qual_norm not in ("qualified", "approved", "active", "true"):
        score += 1
        reasons.append(f"Operational status '{qualification_status}' (prototype metadata)")

    if score >= 3:
        level = "High"
    elif score >= 1:
        level = "Medium"
    else:
        level = "Low"

    if not reasons:
        reasons.append("Within prototype lead-time and on-time delivery thresholds")

    return {
        "risk_level": level,
        "risk_score": score,
        "risk_reasons": reasons,
        "advisory_note": "Rule-based indicator only; requires human procurement review.",
    }


def detect_demand_surge(
    baseline_daily_avg: float,
    forecast_daily_avg: float,
    threshold_pct: float = 25.0,
) -> Dict[str, Any]:
    """Flag demand surge when 7-day forecast exceeds historical baseline by threshold_pct."""
    if baseline_daily_avg <= 0:
        return {"is_surge": False, "change_pct": None, "status": "Insufficient baseline"}
    change_pct = ((forecast_daily_avg - baseline_daily_avg) / baseline_daily_avg) * 100.0
    is_surge = change_pct >= threshold_pct
    return {
        "is_surge": is_surge,
        "change_pct": round(change_pct, 1),
        "status": "Surge Detected" if is_surge else "Normal",
    }


def evaluate_model_health(
    baseline_wape: Optional[float],
    current_wape: Optional[float],
    degradation_threshold_pct: float = 12.0,
) -> Dict[str, Any]:
    """Use the workflow's absolute WAPE threshold, expressed in percent."""
    if current_wape is None:
        return {
            "status": "Unavailable",
            "degradation_pct": None,
            "retraining_recommended": None,
            "reason": "Monitoring metrics unavailable from data source.",
        }
    degradation = None
    if baseline_wape is not None and baseline_wape > 0:
        degradation = round((current_wape - baseline_wape) / baseline_wape * 100.0, 1)
    status = "Healthy"
    if current_wape >= degradation_threshold_pct:
        status = "Degraded"
    elif current_wape >= degradation_threshold_pct * 0.9:
        status = "Watch"
    return {
        "status": status,
        "degradation_pct": degradation,
        "retraining_recommended": status == "Degraded",
        "reason": f"WAPE {current_wape:.2f}% against the {degradation_threshold_pct:.0f}% demo threshold.",
    }
