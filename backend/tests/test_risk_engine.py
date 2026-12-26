from __future__ import annotations

from app.services.risk_engine import (
    classify_expiry_severity,
    classify_shortage_severity,
    detect_demand_surge,
    evaluate_model_health,
    evaluate_supplier_risk,
    normalize_rate,
)


def test_normalize_rate():
    assert normalize_rate(0.925) == 92.5
    assert normalize_rate(88.4) == 88.4
    assert normalize_rate(None) is None


def test_classify_shortage_severity():
    assert classify_shortage_severity(500, days_until_shortage=5) == "Critical"
    assert classify_shortage_severity(50, days_until_shortage=1) == "Critical"
    assert classify_shortage_severity(250, days_until_shortage=5) == "High"
    assert classify_shortage_severity(100, days_until_shortage=6) == "Medium"
    assert classify_shortage_severity(0, days_until_shortage=6) == "Low"
    assert classify_shortage_severity(10, raw_severity="HIGH") == "High"


def test_classify_expiry_severity():
    assert classify_expiry_severity(15) == "Critical"
    assert classify_expiry_severity(45) == "High"
    assert classify_expiry_severity(75) == "Medium"
    assert classify_expiry_severity(120) == "Low"
    assert classify_expiry_severity(None) == "Unknown"


def test_evaluate_supplier_risk():
    low = evaluate_supplier_risk(7, 96.0, "Qualified")
    assert low["risk_level"] == "Low"

    high = evaluate_supplier_risk(16, 81.0, "Under Review")
    assert high["risk_level"] == "High"
    assert high["risk_score"] >= 3


def test_detect_demand_surge():
    normal = detect_demand_surge(100.0, 110.0, threshold_pct=25.0)
    assert normal["is_surge"] is False
    surge = detect_demand_surge(100.0, 140.0, threshold_pct=25.0)
    assert surge["is_surge"] is True
    assert surge["change_pct"] == 40.0


def test_evaluate_model_health():
    assert evaluate_model_health(8.0, None)["status"] == "Unavailable"
    assert evaluate_model_health(8.0, 8.4)["status"] == "Healthy"
    assert evaluate_model_health(8.0, 9.0)["status"] == "Healthy"
    assert evaluate_model_health(8.0, 11.0)["status"] == "Watch"
    degraded = evaluate_model_health(8.0, 12.0)
    assert degraded["status"] == "Degraded"
    assert degraded["retraining_recommended"] is True
