export interface DataProvenance {
  mode: "live" | "snapshot" | "demo";
  is_live: boolean;
  is_synthetic_data: boolean;
  source_label: string;
  exported_at: string | null;
  reference_date: string | null;
  forecast_horizon_label: string | null;
  notice: string | null;
  tables_queried: string[];
  missing_tables: string[];
  unavailable_fields: string[];
  advisory_only: boolean;
  generated_at: string;
}

export interface ApiEnvelope {
  provenance: DataProvenance;
  filters_applied: Record<string, string | null>;
  warnings: string[];
}

export interface HealthResponse {
  status: string;
  app_version: string;
  mode: "live" | "snapshot" | "demo";
  is_live: boolean;
  databricks_configured: boolean;
  databricks_connected: boolean;
  select_1_ok: boolean | null;
  snapshot_loaded: boolean;
  snapshot_exported_at: string | null;
  missing_env_vars: string[];
  catalog: string;
  server_hostname: string | null;
  cache: Record<string, number>;
  configuration_instructions: string[];
  connection_error: string | null;
  reference_date: string | null;
  checked_at: string;
}

export interface FiltersResponse {
  provenance: DataProvenance;
  medicines: string[];
  regions: string[];
  warehouses: string[];
  suppliers: string[];
  date_range: { min: string | null; max: string | null };
  forecast_date_range: { min: string | null; max: string | null };
}

export interface OverviewResponse extends ApiEnvelope {
  kpis: {
    total_medicines: number | null;
    total_available_inventory: number | null;
    shortage_alerts: number | null;
    peak_shortage_units: number | null;
    expiry_units_at_risk: number | null;
    critical_expiry_batches: number | null;
    model_health_status: string | null;
    latest_wape_pct: number | null;
  };
  regional_risk: Array<{
    region: string;
    available_stock: number | null;
    shortage_qty: number | null;
    expiry_units_at_risk: number | null;
  }>;
  risk_breakdown: Array<{ severity: string; count: number }>;
  demand_snapshot: Array<{
    date: string;
    actual: number | null;
    predicted: number | null;
  }>;
  model_health: Record<string, any>;
  advisory_alerts: Array<{
    type: string;
    severity: string;
    message: string;
    action: string;
  }>;
}

export interface ForecastsResponse extends ApiEnvelope {
  recursive_validation?: {
    run_id?: number;
    captured_at?: string;
    report?: {
      model_uri: string;
      gates_passed: boolean;
      limitations: string;
      horizons: Array<{
        horizon_day: number;
        status: string;
        coverage_pct?: number;
        wape_pct?: number | null;
        calibration_origins?: number;
        evaluation_origins?: number;
      }>;
    };
  };
  uncertainty?: {
    status?: string;
    kind?: string;
    target_coverage_pct?: number;
    historical_coverage_pct?: number;
    calibration_start?: string;
    calibration_end?: string;
    calibration_days?: number;
    evaluation_start?: string;
    evaluation_end?: string;
    evaluation_days?: number;
    note?: string;
  };
  summary: {
    reference_date: string | null;
    forecast_window: string | null;
    horizon_days: number | null;
    total_7d_predicted_demand: number | null;
    historical_avg_daily_demand: number | null;
    surge_alerts_count: number | null;
    model_name: string;
  };
  historical: Array<{ date: string; actual_demand: number }>;
  forecasts: Array<{
    forecast_date: string;
    predicted_demand: number;
    lower_bound: number | null;
    upper_bound: number | null;
    estimated_lower_bound?: number;
    estimated_upper_bound?: number;
  }>;
  demand_surge_alerts: Array<{
    medicine_id: string;
    region: string;
    baseline_daily_avg: number;
    forecast_daily_avg: number;
    change_pct: number;
    status: string;
  }>;
}

export interface ShortagesResponse extends ApiEnvelope {
  summary: {
    unique_sku_region_alerts: number | null;
    total_peak_shortage_units: number | null;
    critical_alerts: number | null;
    high_alerts: number | null;
    raw_horizon_rows: number | null;
  };
  methodology_note: string;
  records: Array<{
    medicine_id: string | null;
    region: string | null;
    expected_shortage_date: string | null;
    first_shortage_date: string | null;
    horizon_day?: number;
    shortage_qty: number | null;
    is_cumulative_shortage: boolean;
    projected_stock_balance?: number;
    available_stock_ref: number | null;
    risk_score: number | null;
    severity: string;
  }>;
  by_region: Array<{ region: string; shortage_qty: number }>;
  by_severity: Array<{ severity: string; count: number }>;
}

export interface InventoryResponse extends ApiEnvelope {
  planning?: {
    kind?: string;
    assumptions?: string[];
    positions_estimated?: number;
    reorder_candidates?: number;
    low_buffer_positions?: number;
    positions?: Array<{
      medicine_id: string;
      region: string;
      warehouse_id: string;
      gross_stock: number;
      estimated_daily_demand: number;
      suggested_safety_stock: number;
      estimated_gross_days_of_cover: number | null;
      suggested_reorder_point: number | null;
      candidate_supplier: { supplier_id: string; lead_time_days: number; on_time_rate_pct: number } | null;
      reorder_suggested: boolean | null;
      status: string;
    }>;
  };
  summary: {
    total_available_stock: number | null;
    total_reserved_stock: number | null;
    unique_medicines: number | null;
    warehouses_count: number | null;
    low_cover_positions: number | null;
    inventory_positions?: number;
  };
  by_region: Array<{ region: string; available_stock: number }>;
  by_warehouse: Array<{
    warehouse_id: string;
    region: string | null;
    available_stock: number;
    reserved_stock: number | null;
    sku_count: number;
  }>;
  records: Array<{
    medicine_id: string | null;
    region: string | null;
    warehouse_id: string | null;
    supplier_id: string | null;
    available_stock: number;
    reserved_stock: number | null;
    safety_stock: number | null;
    days_of_cover?: number;
    snapshot_date?: string | null;
  }>;
}

export interface TransfersResponse extends ApiEnvelope {
  summary: {
    recommended_transfers: number | null;
    total_recommended_units: number | null;
    pending_approval_count: number | null;
  };
  records: Array<{
    transfer_id: string;
    medicine_id: string | null;
    source_region: string | null;
    source_warehouse: string | null;
    destination_region: string | null;
    destination_warehouse: string | null;
    recommended_transfer_qty: number | null;
    approval_status: string;
    rationale?: string;
  }>;
  flow_matrix: Array<{
    source_region: string;
    destination_region: string;
    transfer_qty: number;
  }>;
}

export interface ExpiryResponse extends ApiEnvelope {
  summary: {
    batches_monitored: number | null;
    total_units_at_risk: number | null;
    critical_batches_30d: number | null;
    high_batches_60d: number | null;
  };
  buckets: Array<{ bucket: string; units_at_risk: number }>;
  records: Array<{
    batch_id: string;
    medicine_id: string | null;
    region: string | null;
    warehouse_id: string | null;
    expiry_date: string | null;
    days_to_expiry: number | null;
    units_at_risk: number | null;
    risk_level: string;
    bucket: string;
  }>;
}

export interface SuppliersResponse extends ApiEnvelope {
  summary: {
    total_suppliers: number | null;
    qualified_count: number | null;
    avg_lead_time_days: number | null;
    avg_on_time_rate_pct: number | null;
    high_risk_suppliers: number | null;
  };
  risk_rules: Array<{ rule_id: string; name: string; condition: string; type: string }>;
  records: Array<{
    supplier_id: string;
    supplier_label: string;
    base_region: string | null;
    lead_time_days: number | null;
    on_time_rate_pct: number | null;
    qualification_status: string;
    risk_level: string;
    risk_score: number;
    risk_reasons: string[];
    advisory_note: string;
  }>;
}

export interface MonitoringResponse extends ApiEnvelope {
  governance?: {
    captured_at?: string | null;
    champion_alias?: string;
    champion_version?: string | null;
    previous_version?: string | null;
    promotion_verified?: boolean;
    note?: string;
    validation?: {
      scenario: string | null;
      run_id: string;
      champion_wape_pct: number | null;
      challenger_wape_pct: number | null;
      improvement_pct: number | null;
      gates_passed: boolean;
      workflow_execution_verified: boolean;
    } | null;
  };
  workflow_evidence?: {
    job_name: string;
    captured_at: string;
    runs: Array<{
      run_id: number;
      start_time: number;
      state: { result_state?: string; life_cycle_state?: string };
      tasks: Array<{ task_key: string; state: { result_state?: string; life_cycle_state?: string } }>;
    }>;
  };
  summary: {
    active_model: string;
    active_version: string;
    health_status: string;
    baseline_wape_pct: number | null;
    latest_wape_pct: number | null;
    peak_surge_wape_pct: number | null;
    retraining_triggers_observed: number | null;
  };
  monitoring_series: Array<{
    date: string | null;
    scenario: string;
    model_version: string;
    mae: number | null;
    rmse: number | null;
    wape: number | null;
    retrain_decision: string;
  }>;
  degradation_alerts: Array<{
    status: string;
    degradation_pct: number | null;
    retraining_recommended: boolean | null;
    reason: string;
  }>;
  surge_comparison: Array<{
    scenario: string;
    mae: number | null;
    rmse: number | null;
    wape: number | null;
  }>;
  retraining_decisions: Array<{
    date: string | null;
    scenario: string;
    wape: number | null;
    decision: string;
  }>;
}

export interface ModelPerformanceResponse extends ApiEnvelope {
  model_info: {
    registered_model: string;
    algorithm: string;
    baseline_version: string;
    workflow: string;
    governance_note: string;
  };
  metrics: { mae: number | null; rmse: number | null; wape: number | null };
  metrics_by_scenario: Array<{
    scenario: string;
    mae: number | null;
    rmse: number | null;
    wape: number | null;
    samples: number;
  }>;
  actual_vs_predicted: Array<{
    date: string;
    actual: number;
    predicted: number;
    scenario?: string;
  }>;
  feature_count: number | null;
}

export interface TableStatus {
  table: string;
  exists: boolean;
  row_count: number | null;
  columns: string[];
  error: string | null;
}

export interface DataQualityResponse extends ApiEnvelope {
  summary: {
    bronze_records: number | null;
    silver_valid_records: number | null;
    quarantined_records: number | null;
    validation_pass_rate_pct: number | null;
    tables_healthy: number;
    tables_expected: number;
  };
  layers: Array<{
    layer: string;
    description: string;
    records: number | null;
    status: string;
  }>;
  tables: TableStatus[];
  quarantine_reasons: Array<{ reason: string; count: number }>;
}

export interface RollbackResponse extends ApiEnvelope {
  summary: {
    total_rollback_events: number | null;
    verified_events: number | null;
    unverified_events: number | null;
    current_baseline_version: string;
  };
  events: Array<{
    event_id: string;
    timestamp: string | null;
    from_version: string | null;
    to_version: string | null;
    trigger_reason: string | null;
    verification_status: string;
    verified: boolean;
    model_alias?: string | null;
    current_alias_version?: string | null;
    registry_checked_at?: string | null;
    execution_finished_at?: string | null;
    evidence_notebook?: string | null;
    note?: string;
  }>;
  verification_note: string;
}

export interface ArchitectureResponse {
  provenance: DataProvenance;
  workspace: Record<string, string>;
  notebooks: Array<{ id: string; name: string; stage: string; description: string }>;
  tables: Array<{ schema: string; table: string; full_name: string }>;
  layers: Array<{ name: string; purpose: string; objects: string[] }>;
  phases: Array<{ phase: string; status: string; items: string[] }>;
}
export interface AssistantReply {
  answer: string;
  engine: "openai" | "local";
  mode: string;
  reference_date: string;
  exported_at: string;
  sources: { label: string; href: string }[];
  evidence: { label: string; value: string; detail: string }[];
  followups: string[];
  warnings: string[];
}

export interface AssistantCapabilities {
  engine: "openai" | "local";
  mode: string;
  notice: string;
  starters: string[];
}

export interface DiseaseMetrics { wape: number | null; mae: number | null; rmse: number | null; rows: number }
export interface DiseaseDemandResponse {
  status: string; region: string; disease: string; medicine: string | null;
  regions: string[]; diseases: string[];
  medicines: { medicine_id: string; generic_name: string; source_url: string; source_page: number; name_origin: string; sku_origin: string; sales_origin: string }[];
  available_diseases_by_region: Record<string, string[]>;
  provenance: { outbreak_origin: string; outbreak_year: number; sales_origin: string; medicine_names_origin: string; sku_assignment_origin: string; retrieved_at: string | null; reference_date: string | null; trained_at: string | null; geography: string | null; availability_policy: string | null; sales_source_note: string };
  summary: { reports_downloaded: number; report_weeks_reviewed: number; expected_weeks: number; official_events_all_regions: number; selected_events: number; selected_reported_cases: number | null; events_known_at_origin: number; synthetic_training_rows: number | null; production_ready: boolean };
  history: { week: number; week_end: string; reported_event_cases: number | null; reported_events: number; report_reviewed: boolean; coverage: string }[];
  events: { event_id: string; region: string; district: string; disease: string; reported_cases: number; reported_deaths: number | null; onset_date: string; district_reported_date: string | null; report_week: number; report_year: number; report_week_end: string; assumed_available_at: string; source_url: string; source_page: number }[];
  forecasts: { medicine_id: string; generic_name: string; region: string; disease: string; date: string; sales_only_units: number; outbreak_context_units: number }[];
  model_comparison: { metrics_scope: string; selected_region: { region: string; baseline: DiseaseMetrics; augmented: DiseaseMetrics; exposed_evaluation_rows: number } | null; all_regions: { baseline: DiseaseMetrics; augmented: DiseaseMetrics; improvement_pct: number | null; preferred_in_simulation: string; material_improvement: boolean; minimum_material_improvement_pct: number; unique_source_events: number; exposed_evaluation_rows: number; production_ready: boolean } | null; evaluation: { kind: string; origins: string[]; future_report_policy: string } | null; base_features: string[]; outbreak_features: string[]; hyperparameters: Record<string, number> | null; model_family: string; model_sources_match: boolean };
  sources: { label: string; url: string }[]; warnings: string[];
}
