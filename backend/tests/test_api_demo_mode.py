from __future__ import annotations

from fastapi.testclient import TestClient


def test_all_required_endpoints_return_200_in_demo_mode(demo_client: TestClient):
    endpoints = [
        "/api/health",
        "/api/filters",
        "/api/overview",
        "/api/forecasts",
        "/api/shortages",
        "/api/inventory",
        "/api/transfers",
        "/api/expiry",
        "/api/suppliers",
        "/api/monitoring",
        "/api/model-performance",
        "/api/data-quality",
        "/api/rollback",
        "/api/architecture",
    ]
    for path in endpoints:
        resp = demo_client.get(path)
        assert resp.status_code == 200, f"{path} failed with {resp.status_code}: {resp.text}"
        assert resp.headers.get("X-PharmaShield-Mode") == "demo"


def test_demo_provenance_explicitly_labelled(demo_client: TestClient):
    data = demo_client.get("/api/overview").json()
    prov = data["provenance"]
    assert prov["mode"] == "demo"
    assert prov["is_live"] is False
    assert prov["is_synthetic_data"] is True
    assert prov["advisory_only"] is True
    assert prov["reference_date"] == "2025-12-31"


def test_shortages_avoid_double_counting_cumulative_quantities(demo_client: TestClient):
    data = demo_client.get("/api/shortages").json()
    summary = data["summary"]
    records = data["records"]
    # Verify total_peak_shortage_units equals sum of max per (medicine_id, region), not naive sum
    peaks = {}
    for r in records:
        key = (r["medicine_id"], r["region"])
        peaks[key] = max(peaks.get(key, 0.0), float(r["shortage_qty"]))
    assert summary["unique_sku_region_alerts"] == len(peaks)
    assert round(summary["total_peak_shortage_units"], 1) == round(sum(peaks.values()), 1)
    if len(records) > len(peaks):
        assert summary["total_peak_shortage_units"] < sum(float(r["shortage_qty"]) for r in records)


def test_filters_narrow_results(demo_client: TestClient):
    fcst = demo_client.get("/api/forecasts?medicine=MED-003&region=Bengaluru").json()
    assert fcst["filters_applied"]["medicine_id"] == "MED-003"
    assert fcst["filters_applied"]["region"] == "Bengaluru"
    assert len(fcst["forecasts"]) == 7

    inv = demo_client.get("/api/inventory?region=Mumbai").json()
    assert all(r["region"] == "Mumbai" for r in inv["records"])
    assert len(inv["by_warehouse"]) == 2


def test_swagger_docs_available(demo_client: TestClient):
    assert demo_client.get("/docs").status_code == 200
    assert demo_client.get("/openapi.json").status_code == 200
