from __future__ import annotations

import re
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.schemas import (
    ArchitectureResponse,
    DataQualityResponse,
    ExpiryResponse,
    FiltersResponse,
    ForecastsResponse,
    HealthResponse,
    InventoryResponse,
    ModelPerformanceResponse,
    MonitoringResponse,
    OverviewResponse,
    RollbackResponse,
    ShortagesResponse,
    SuppliersResponse,
    TransfersResponse,
)
from app.services.data_service import PharmaShieldDataService

router = APIRouter(prefix="/api", tags=["PharmaShield AI"])

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SAFE_FILTER_RE = re.compile(r"^[A-Za-z0-9_\- ]{1,64}$")


def get_service(request: Request) -> PharmaShieldDataService:
    return request.app.state.data_service


def _validate_optional_text(value: Optional[str], field_name: str) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned or cleaned.lower() == "all":
        return None
    if not _SAFE_FILTER_RE.match(cleaned):
        raise HTTPException(
            status_code=422,
            detail=f"Invalid characters in '{field_name}' filter parameter.",
        )
    return cleaned


def _validate_optional_date(value: Optional[str], field_name: str) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not _ISO_DATE_RE.match(cleaned):
        raise HTTPException(
            status_code=422,
            detail=f"'{field_name}' must use ISO date format YYYY-MM-DD.",
        )
    try:
        date.fromisoformat(cleaned)
    except ValueError:
        raise HTTPException(status_code=422, detail=f"'{field_name}' must be a valid calendar date.") from None
    return cleaned


def _validate_date_order(date_from: Optional[str], date_to: Optional[str]) -> None:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status_code=422,
            detail="'date_from' cannot be later than 'date_to'.",
        )


@router.get("/health", response_model=HealthResponse, summary="Health & Databricks connectivity status")
def health(service: PharmaShieldDataService = Depends(get_service)) -> HealthResponse:
    return service.get_health()


@router.get("/filters", response_model=FiltersResponse, summary="Available filter options")
def filters(service: PharmaShieldDataService = Depends(get_service)) -> FiltersResponse:
    return service.get_filters()


@router.get("/overview", response_model=OverviewResponse, summary="Executive Overview KPIs & risk snapshot")
def overview(
    medicine: Optional[str] = Query(None, description="Filter by medicine SKU ID (e.g. MED-003)"),
    region: Optional[str] = Query(None, description="Filter by region (e.g. Bengaluru, Mumbai, Hyderabad)"),
    service: PharmaShieldDataService = Depends(get_service),
) -> OverviewResponse:
    return service.get_overview(
        medicine_id=_validate_optional_text(medicine, "medicine"),
        region=_validate_optional_text(region, "region"),
    )


@router.get("/forecasts", response_model=ForecastsResponse, summary="Historical vs 7-day demand forecasts")
def forecasts(
    medicine: Optional[str] = Query(None, description="Filter by medicine SKU ID"),
    region: Optional[str] = Query(None, description="Filter by region"),
    date_from: Optional[str] = Query(None, description="Historical start date (YYYY-MM-DD)"),
    date_to: Optional[str] = Query(None, description="Historical end date (YYYY-MM-DD)"),
    service: PharmaShieldDataService = Depends(get_service),
) -> ForecastsResponse:
    d_from = _validate_optional_date(date_from, "date_from")
    d_to = _validate_optional_date(date_to, "date_to")
    _validate_date_order(d_from, d_to)
    return service.get_forecasts(
        medicine_id=_validate_optional_text(medicine, "medicine"),
        region=_validate_optional_text(region, "region"),
        date_from=d_from,
        date_to=d_to,
    )


@router.get("/shortages", response_model=ShortagesResponse, summary="Projected shortage risk alerts")
def shortages(
    medicine: Optional[str] = Query(None, description="Filter by medicine SKU ID"),
    region: Optional[str] = Query(None, description="Filter by region"),
    date_from: Optional[str] = Query(None, description="Expected shortage start date (YYYY-MM-DD)"),
    date_to: Optional[str] = Query(None, description="Expected shortage end date (YYYY-MM-DD)"),
    service: PharmaShieldDataService = Depends(get_service),
) -> ShortagesResponse:
    d_from = _validate_optional_date(date_from, "date_from")
    d_to = _validate_optional_date(date_to, "date_to")
    _validate_date_order(d_from, d_to)
    return service.get_shortages(
        medicine_id=_validate_optional_text(medicine, "medicine"),
        region=_validate_optional_text(region, "region"),
        date_from=d_from,
        date_to=d_to,
    )


@router.get("/inventory", response_model=InventoryResponse, summary="Warehouse and regional inventory")
def inventory(
    medicine: Optional[str] = Query(None, description="Filter by medicine SKU ID"),
    region: Optional[str] = Query(None, description="Filter by region"),
    warehouse: Optional[str] = Query(None, description="Filter by warehouse ID"),
    service: PharmaShieldDataService = Depends(get_service),
) -> InventoryResponse:
    return service.get_inventory(
        medicine_id=_validate_optional_text(medicine, "medicine"),
        region=_validate_optional_text(region, "region"),
        warehouse_id=_validate_optional_text(warehouse, "warehouse"),
    )


@router.get("/transfers", response_model=TransfersResponse, summary="Advisory inventory redistribution recommendations")
def transfers(
    medicine: Optional[str] = Query(None, description="Filter by medicine SKU ID"),
    region: Optional[str] = Query(None, description="Filter by source or destination region"),
    service: PharmaShieldDataService = Depends(get_service),
) -> TransfersResponse:
    return service.get_transfers(
        medicine_id=_validate_optional_text(medicine, "medicine"),
        region=_validate_optional_text(region, "region"),
    )


@router.get("/expiry", response_model=ExpiryResponse, summary="Batch-level expiry risk intelligence")
def expiry(
    medicine: Optional[str] = Query(None, description="Filter by medicine SKU ID"),
    region: Optional[str] = Query(None, description="Filter by region"),
    service: PharmaShieldDataService = Depends(get_service),
) -> ExpiryResponse:
    return service.get_expiry(
        medicine_id=_validate_optional_text(medicine, "medicine"),
        region=_validate_optional_text(region, "region"),
    )


@router.get("/suppliers", response_model=SuppliersResponse, summary="Supplier reliability & rule-based risk")
def suppliers(
    region: Optional[str] = Query(None, description="Filter by supplier base region"),
    service: PharmaShieldDataService = Depends(get_service),
) -> SuppliersResponse:
    return service.get_suppliers(region=_validate_optional_text(region, "region"))


@router.get("/monitoring", response_model=MonitoringResponse, summary="MLOps drift monitoring & retraining decisions")
def monitoring(service: PharmaShieldDataService = Depends(get_service)) -> MonitoringResponse:
    return service.get_monitoring()


@router.get("/model-performance", response_model=ModelPerformanceResponse, summary="Actual vs predicted & MAE/RMSE/WAPE")
def model_performance(
    medicine: Optional[str] = Query(None, description="Filter by medicine SKU ID"),
    region: Optional[str] = Query(None, description="Filter by region"),
    service: PharmaShieldDataService = Depends(get_service),
) -> ModelPerformanceResponse:
    return service.get_model_performance(
        medicine_id=_validate_optional_text(medicine, "medicine"),
        region=_validate_optional_text(region, "region"),
    )


@router.get("/data-quality", response_model=DataQualityResponse, summary="Bronze/Silver/Quarantine/Gold DataOps status")
def data_quality(service: PharmaShieldDataService = Depends(get_service)) -> DataQualityResponse:
    return service.get_data_quality()


@router.get("/rollback", response_model=RollbackResponse, summary="Model rollback events & verification status")
def rollback(service: PharmaShieldDataService = Depends(get_service)) -> RollbackResponse:
    return service.get_rollback()


@router.get("/architecture", response_model=ArchitectureResponse, summary="Existing Azure Databricks architecture metadata")
def architecture(service: PharmaShieldDataService = Depends(get_service)) -> ArchitectureResponse:
    return service.get_architecture()
