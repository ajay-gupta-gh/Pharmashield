from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class DataProvenance(BaseModel):
    """Explicit metadata distinguishing live Databricks results from offline demo data."""

    mode: str = Field(..., description="live, snapshot (local Databricks export), or demo (generated synthetic data)")
    is_live: bool
    is_synthetic_data: bool = True
    source_label: str
    exported_at: Optional[str] = None
    reference_date: Optional[str] = Field(
        None,
        description="Historical simulation reference date (not today's real-world date).",
    )
    forecast_horizon_label: Optional[str] = None
    notice: Optional[str] = None
    tables_queried: List[str] = Field(default_factory=list)
    missing_tables: List[str] = Field(default_factory=list)
    unavailable_fields: List[str] = Field(default_factory=list)
    advisory_only: bool = True
    generated_at: str


class ApiEnvelope(BaseModel):
    """Standard metadata wrapper embedded in every endpoint response."""

    provenance: DataProvenance
    filters_applied: Dict[str, Optional[str]] = Field(default_factory=dict)
    warnings: List[str] = Field(default_factory=list)


class TableStatus(BaseModel):
    table: str
    exists: bool
    row_count: Optional[int] = None
    columns: List[str] = Field(default_factory=list)
    error: Optional[str] = None


class HealthResponse(BaseModel):
    status: str
    app_version: str
    mode: str
    is_live: bool
    databricks_configured: bool
    databricks_connected: bool
    select_1_ok: Optional[bool] = None
    snapshot_loaded: bool = False
    snapshot_exported_at: Optional[str] = None
    missing_env_vars: List[str] = Field(default_factory=list)
    catalog: str
    server_hostname: Optional[str] = None
    cache: Dict[str, int] = Field(default_factory=dict)
    configuration_instructions: List[str] = Field(default_factory=list)
    connection_error: Optional[str] = None
    reference_date: Optional[str] = None
    checked_at: str


class FiltersResponse(BaseModel):
    provenance: DataProvenance
    medicines: List[str]
    regions: List[str]
    warehouses: List[str]
    suppliers: List[str]
    date_range: Dict[str, Optional[str]]
    forecast_date_range: Dict[str, Optional[str]]


class OverviewResponse(ApiEnvelope):
    kpis: Dict[str, Any]
    regional_risk: List[Dict[str, Any]]
    risk_breakdown: List[Dict[str, Any]]
    demand_snapshot: List[Dict[str, Any]]
    model_health: Dict[str, Any]
    advisory_alerts: List[Dict[str, Any]]


class ForecastsResponse(ApiEnvelope):
    recursive_validation: Dict[str, Any] = Field(default_factory=dict)
    uncertainty: Dict[str, Any] = Field(default_factory=dict)
    summary: Dict[str, Any]
    historical: List[Dict[str, Any]]
    forecasts: List[Dict[str, Any]]
    demand_surge_alerts: List[Dict[str, Any]]


class ShortagesResponse(ApiEnvelope):
    summary: Dict[str, Any]
    methodology_note: str
    records: List[Dict[str, Any]]
    by_region: List[Dict[str, Any]]
    by_severity: List[Dict[str, Any]]


class InventoryResponse(ApiEnvelope):
    planning: Dict[str, Any] = Field(default_factory=dict)
    summary: Dict[str, Any]
    by_region: List[Dict[str, Any]]
    by_warehouse: List[Dict[str, Any]]
    records: List[Dict[str, Any]]


class TransfersResponse(ApiEnvelope):
    summary: Dict[str, Any]
    records: List[Dict[str, Any]]
    flow_matrix: List[Dict[str, Any]]


class ExpiryResponse(ApiEnvelope):
    summary: Dict[str, Any]
    buckets: List[Dict[str, Any]]
    records: List[Dict[str, Any]]


class SuppliersResponse(ApiEnvelope):
    summary: Dict[str, Any]
    risk_rules: List[Dict[str, Any]]
    records: List[Dict[str, Any]]


class MonitoringResponse(ApiEnvelope):
    governance: Dict[str, Any] = Field(default_factory=dict)
    summary: Dict[str, Any]
    monitoring_series: List[Dict[str, Any]]
    degradation_alerts: List[Dict[str, Any]]
    surge_comparison: List[Dict[str, Any]]
    retraining_decisions: List[Dict[str, Any]]
    workflow_evidence: Dict[str, Any] = Field(default_factory=dict)


class ModelPerformanceResponse(ApiEnvelope):
    model_info: Dict[str, Any]
    metrics: Dict[str, Optional[float]]
    metrics_by_scenario: List[Dict[str, Any]]
    actual_vs_predicted: List[Dict[str, Any]]
    feature_count: Optional[int] = None


class DataQualityResponse(ApiEnvelope):
    summary: Dict[str, Any]
    layers: List[Dict[str, Any]]
    tables: List[TableStatus]
    quarantine_reasons: List[Dict[str, Any]]


class RollbackResponse(ApiEnvelope):
    summary: Dict[str, Any]
    events: List[Dict[str, Any]]
    verification_note: str


class ArchitectureResponse(BaseModel):
    provenance: DataProvenance
    workspace: Dict[str, Any]
    notebooks: List[Dict[str, Any]]
    tables: List[Dict[str, Any]]
    layers: List[Dict[str, Any]]
    phases: List[Dict[str, Any]]
