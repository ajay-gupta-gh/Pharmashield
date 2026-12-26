import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { EChartsOption } from "echarts";
import {
  Activity,
  AlertTriangle,
  Boxes,
  CalendarX2,
  Pill,
  ShieldAlert,
} from "lucide-react";
import { api } from "@/lib/api";
import { formatNumber, formatPercent, severityVariant } from "@/lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { EChartsPanel } from "@/components/charts/EChartsPanel";
import { KpiCard } from "@/components/shared/KpiCard";
import { ModeBanner } from "@/components/shared/ModeBanner";
import { FilterBar } from "@/components/shared/FilterBar";
import { EmptyState, ErrorState, PageLoadingSkeleton } from "@/components/shared/States";

export function OverviewPage() {
  const [region, setRegion] = useState("");
  const [medicine, setMedicine] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["overview", medicine, region],
    queryFn: () => api.overview({ medicine, region }),
  });

  const demandOption = useMemo<EChartsOption>(() => {
    const pts = data?.demand_snapshot ?? [];
    return {
      tooltip: { trigger: "axis" },
      legend: { top: 0, right: 8, textStyle: { fontSize: 11 } },
      xAxis: { type: "category", data: pts.map((p) => p.date.slice(5)) },
      yAxis: { type: "value", name: "Units", nameTextStyle: { fontSize: 10 } },
      series: [
        {
          name: "Historical Demand",
          type: "line",
          smooth: true,
          symbol: "circle",
          symbolSize: 5,
          lineStyle: { color: "#0B1F3A", width: 2.5 },
          itemStyle: { color: "#0B1F3A" },
          areaStyle: { color: "rgba(11, 31, 58, 0.08)" },
          data: pts.map((p) => p.actual),
        },
        {
          name: "7-Day Forecast",
          type: "line",
          smooth: true,
          symbol: "diamond",
          symbolSize: 6,
          lineStyle: { color: "#0D9488", width: 2.5, type: "dashed" },
          itemStyle: { color: "#0D9488" },
          areaStyle: { color: "rgba(13, 148, 136, 0.12)" },
          data: pts.map((p) => p.predicted),
        },
      ],
    };
  }, [data]);

  const regionalOption = useMemo<EChartsOption>(() => {
    const rows = data?.regional_risk ?? [];
    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      legend: { top: 0, right: 8, textStyle: { fontSize: 11 } },
      xAxis: { type: "category", data: rows.map((r) => r.region) },
      yAxis: { type: "value", name: "Units", nameTextStyle: { fontSize: 10 } },
      series: [
        {
          name: "Available Stock",
          type: "bar",
          barMaxWidth: 28,
          itemStyle: { color: "#0B1F3A", borderRadius: [4, 4, 0, 0] },
          data: rows.map((r) => r.available_stock ?? 0),
        },
        {
          name: "Peak Shortage",
          type: "bar",
          barMaxWidth: 28,
          itemStyle: { color: "#E11D48", borderRadius: [4, 4, 0, 0] },
          data: rows.map((r) => r.shortage_qty ?? 0),
        },
        {
          name: "Expiry Units at Risk",
          type: "bar",
          barMaxWidth: 28,
          itemStyle: { color: "#F59E0B", borderRadius: [4, 4, 0, 0] },
          data: rows.map((r) => r.expiry_units_at_risk ?? 0),
        },
      ],
    };
  }, [data]);

  const severityOption = useMemo<EChartsOption>(() => {
    const items = (data?.risk_breakdown ?? []).filter((b) => b.count > 0);
    const palette: Record<string, string> = {
      Critical: "#E11D48",
      High: "#F97316",
      Medium: "#F59E0B",
      Low: "#10B981",
    };
    return {
      tooltip: { trigger: "item" },
      legend: { bottom: 0, textStyle: { fontSize: 11 } },
      series: [
        {
          name: "Alerts by Severity",
          type: "pie",
          radius: ["48%", "74%"],
          center: ["50%", "44%"],
          avoidLabelOverlap: true,
          itemStyle: { borderRadius: 6, borderColor: "transparent", borderWidth: 2 },
          label: { show: false },
          data: items.map((item) => ({
            name: item.severity,
            value: item.count,
            itemStyle: { color: palette[item.severity] ?? "#64748B" },
          })),
        },
      ],
    };
  }, [data]);

  if (isLoading) return <PageLoadingSkeleton />;
  if (error) return <ErrorState message={(error as Error).message} onRetry={() => refetch()} />;
  if (!data) return null;

  const { kpis } = data;

  return (
    <div className="space-y-5 page-enter">
      <ModeBanner provenance={data.provenance} warnings={data.warnings} />

      <FilterBar
        medicine={medicine}
        region={region}
        onMedicineChange={setMedicine}
        onRegionChange={setRegion}
        onReset={() => {
          setMedicine("");
          setRegion("");
        }}
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <KpiCard
          title="Total Medicines"
          value={formatNumber(kpis.total_medicines)}
          subtitle="Synthetic SKU identifiers"
          icon={Pill}
          accent="navy"
        />
        <KpiCard
          title="Available Inventory"
          value={formatNumber(kpis.total_available_inventory)}
          subtitle="Units across warehouses"
          icon={Boxes}
          accent="teal"
        />
        <KpiCard
          title="Shortage Alerts"
          value={formatNumber(kpis.shortage_alerts)}
          subtitle={
            kpis.peak_shortage_units !== null
              ? `${formatNumber(kpis.peak_shortage_units)} peak deficit units`
              : "Peak deficit unavailable"
          }
          icon={AlertTriangle}
          accent="rose"
          badgeText={kpis.shortage_alerts ? "Deduplicated" : undefined}
          badgeVariant="high"
        />
        <KpiCard
          title="Expiry Risk"
          value={formatNumber(kpis.expiry_units_at_risk)}
          subtitle={
            kpis.critical_expiry_batches !== null
              ? `${formatNumber(kpis.critical_expiry_batches)} batch(es) <= 30d`
              : "Batch counts unavailable"
          }
          icon={CalendarX2}
          accent="amber"
        />
        <KpiCard
          title="Model Health"
          value={kpis.model_health_status ?? "Unavailable"}
          subtitle={`Latest WAPE: ${formatPercent(kpis.latest_wape_pct)}`}
          icon={Activity}
          accent="teal"
          badgeText="XGBoost v1"
          badgeVariant={severityVariant(kpis.model_health_status)}
        />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Demand Pulse (Historical vs 7-Day Forecast)</CardTitle>
            <CardDescription>
              {data.provenance.forecast_horizon_label ?? "Relative to historical simulation reference date"}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {data.demand_snapshot.length > 0 ? (
              <EChartsPanel option={demandOption} height={280} />
            ) : (
              <EmptyState description="No demand history or forecast data available for the selected filters." />
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Shortage Alert Severity</CardTitle>
            <CardDescription>Unique (SKU, region) alerts deduplicated across horizon</CardDescription>
          </CardHeader>
          <CardContent>
            {data.risk_breakdown.some((r) => r.count > 0) ? (
              <EChartsPanel option={severityOption} height={280} />
            ) : (
              <EmptyState description="No shortage risk alerts recorded for this filter selection." />
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Regional Inventory &amp; Risk Distribution</CardTitle>
            <CardDescription>Stock on hand vs peak projected shortage and expiry units at risk</CardDescription>
          </CardHeader>
          <CardContent>
            {data.regional_risk.length > 0 ? (
              <EChartsPanel option={regionalOption} height={270} />
            ) : (
              <EmptyState description="Regional distribution data is currently unavailable." />
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <CardTitle>Advisory Risk Signals</CardTitle>
              <Badge variant="neutral">Human Approval</Badge>
            </div>
            <CardDescription>Transparent alerts computed from backend API tables</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {data.advisory_alerts.length > 0 ? (
              data.advisory_alerts.map((alert, idx) => (
                <div
                  key={`${alert.type}-${idx}`}
                  className="rounded-lg border border-border/70 bg-muted/35 p-3 space-y-1"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
                      <ShieldAlert className="h-3.5 w-3.5 text-teal-600" />
                      {alert.type}
                    </span>
                    <Badge variant={severityVariant(alert.severity)}>{alert.severity}</Badge>
                  </div>
                  <p className="text-xs text-foreground/90">{alert.message}</p>
                  <p className="text-[11px] text-muted-foreground">{alert.action}</p>
                </div>
              ))
            ) : (
              <EmptyState title="No active risk alerts" description="No threshold-breaching alerts detected for the selected slice." />
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
