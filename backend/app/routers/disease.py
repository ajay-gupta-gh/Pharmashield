from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, HTTPException, Query, Request, Response
from app.services.disease_features import REGIONS

router = APIRouter(prefix="/api", tags=["Disease-aware demand"])


@router.get("/disease-demand")
def disease_demand(request: Request, response: Response, region: str = Query("Mumbai", max_length=64),
                   disease: Optional[str] = Query(None, max_length=80), medicine: Optional[str] = Query(None, max_length=64)):
    if region not in REGIONS: raise HTTPException(422, "Select Mumbai, Hyderabad or Bengaluru.")
    service = request.app.state.disease_demand
    valid_diseases = {r["disease"] for r in service.outbreak.get("observations", [])}
    from app.services.disease_demand import REQUESTED_DISEASES
    if disease is not None and disease not in valid_diseases.union(REQUESTED_DISEASES):
        raise HTTPException(422, "Select a listed disease; missing data is not replaced with synthetic outbreak counts.")
    if medicine is not None and medicine not in {r["medicine_id"] for r in service.catalogue.get("medicines", [])}:
        raise HTTPException(422, "Select a listed demo medicine SKU.")
    response.headers["Cache-Control"] = "no-store"
    return service.response(region, disease, medicine)
