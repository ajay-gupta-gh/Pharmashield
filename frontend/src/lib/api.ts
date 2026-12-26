import type {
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
} from "@/types/api";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "";

export interface QueryParams {
  medicine?: string;
  region?: string;
  warehouse?: string;
  date_from?: string;
  date_to?: string;
}

function buildUrl(path: string, params?: QueryParams): string {
  const search = new URLSearchParams();
  if (params) {
    Object.entries(params).forEach(([k, v]) => {
      if (v && v !== "all") {
        search.set(k, v);
      }
    });
  }
  const qs = search.toString();
  return `${API_BASE}${path}${qs ? `?${qs}` : ""}`;
}

async function fetchJson<T>(path: string, params?: QueryParams): Promise<T> {
  const res = await fetch(buildUrl(path, params), {
    headers: { Accept: "application/json" },
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      detail = body.detail || body.error || detail;
    } catch {
      // Keep default safe message
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => fetchJson<HealthResponse>("/api/health"),
  filters: () => fetchJson<FiltersResponse>("/api/filters"),
  overview: (params?: QueryParams) => fetchJson<OverviewResponse>("/api/overview", params),
  forecasts: (params?: QueryParams) => fetchJson<ForecastsResponse>("/api/forecasts", params),
  shortages: (params?: QueryParams) => fetchJson<ShortagesResponse>("/api/shortages", params),
  inventory: (params?: QueryParams) => fetchJson<InventoryResponse>("/api/inventory", params),
  transfers: (params?: QueryParams) => fetchJson<TransfersResponse>("/api/transfers", params),
  expiry: (params?: QueryParams) => fetchJson<ExpiryResponse>("/api/expiry", params),
  suppliers: (params?: QueryParams) => fetchJson<SuppliersResponse>("/api/suppliers", params),
  monitoring: () => fetchJson<MonitoringResponse>("/api/monitoring"),
  modelPerformance: (params?: QueryParams) =>
    fetchJson<ModelPerformanceResponse>("/api/model-performance", params),
  dataQuality: () => fetchJson<DataQualityResponse>("/api/data-quality"),
  rollback: () => fetchJson<RollbackResponse>("/api/rollback"),
  architecture: () => fetchJson<ArchitectureResponse>("/api/architecture"),
};
