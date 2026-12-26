import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { EChartsOption } from "echarts";
import { Activity, AlertTriangle, CheckCircle2, Gauge, History, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { formatNumber, formatPercent, severityVariant } from "@/lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EChartsPanel } from "@/components/charts/EChartsPanel";
import { KpiCard } from "@/components/shared/KpiCard";
import { ModeBanner } from "@/components/shared/ModeBanner";
import { FilterBar } from "@/components/shared/FilterBar";
import { EmptyState, ErrorState, PageLoadingSkeleton } from "@/components/shared/States";

export function MLOpsPage() {
  const [medicine, setMedicine] = useState("");
  const [region, setRegion] = useState("");

  const perfQuery = useQuery({
    queryKey: ["model-performance", medicine, region],
    queryFn: () => api.modelPerformance({ medicine, region }),
  });
  const monQuery = useQuery({
    queryKey: ["monitoring"],
    queryFn: api.monitoring,
  });
  const rbQuery = useQuery({
    queryKey: ["rollback"],
    queryFn: api.rollback,
  });

  const isLoading = perfQuery.isLoading || monQuery.isLoading || rbQuery.isLoading;
  const error = perfQuery.error || monQuery.error || rbQuery.error;

  const actualVsPredOption = useMemo<EChartsOption>(() => {
    const pts = perfQuery.data?.actual_vs_predicted ?? [];
    return {
      tooltip: { trigger: "axis" },
      legend: { top: 0, right: 8, textStyle: { fontSize: 11 } },
      xAxis: { type: "category", data: pts.map((p) => p.date.slice(5)) },
      yAxis: { type: "value", name: "Units", nameTextStyle: { fontSize: 10 } },
      series: [
        {
          name: "Actual Demand",
          type: "line",
          smooth: true,
          symbol: "circle",
          symbolSize: 4,
          lineStyle: { color: "#0B1F3A", width: 2.3 },
          itemStyle: { color: "#0B1F3A" },
          data: pts.map((p) => p.actual),
        },
        {
          name: "Predicted Demand (XGBoost)",
          type: "line",
          smooth: true,
          symbol: "diamond",
          symbolSize: 5,
          lineStyle: { color: "#0D9488", width: 2.3, type: "dashed" },
          itemStyle: { color: "#0D9488" },
          data: pts.map((p) => p.predicted),
        },
      ],
    };
  }, [perfQuery.data]);

  const surgeOption = useMemo<EChartsOption>(() => {
    const rows = monQuery.data?.surge_comparison ?? [];
    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      legend: { top: 0, right: 8, textStyle: { fontSize: 11 } },
      xAxis: {
        type: "category",
        data: rows.map((r) => r.scenario),
        axisLabel: { interval: 0, fontSize: 11, hideOverlap: false },
      },
      yAxis: { type: "value", name: "Metric Value", nameTextStyle: { fontSize: 10 } },
      series: [
        {
          name: "MAE",
          type: "bar",
          barMaxWidth: 30,
          itemStyle: { color: "#0B1F3A", borderRadius: [4, 4, 0, 0] },
          data: rows.map((r) => r.mae ?? 0),
        },
        {
          name: "RMSE",
          type: "bar",
          barMaxWidth: 30,
          itemStyle: { color: "#0D9488", borderRadius: [4, 4, 0, 0] },
          data: rows.map((r) => r.rmse ?? 0),
        },
        {
          name: "WAPE (%)",
          type: "bar",
          barMaxWidth: 30,
          itemStyle: { color: "#F59E0B", borderRadius: [4, 4, 0, 0] },
          data: rows.map((r) => r.wape ?? 0),
        },
      ],
    };
  }, [monQuery.data]);

  if (isLoading) return <PageLoadingSkeleton />;
  if (error) {
    return (
      <ErrorState
        message={(error as Error).message}
        onRetry={() => {
          perfQuery.refetch();
          monQuery.refetch();
          rbQuery.refetch();
        }}
      />
    );
  }

  const perf = perfQuery.data!;
  const mon = monQuery.data!;
  const rb = rbQuery.data!;

  return (
    <div className="space-y-5 page-enter">
      <ModeBanner
        provenance={perf.provenance}
        warnings={[...perf.warnings, ...mon.warnings, ...rb.warnings]}
      />

      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-navy-100 bg-navy-50/70 px-4 py-3 text-xs text-navy-900 dark:border-navy-700 dark:bg-navy-800/50 dark:text-slate-100">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-teal-600" />
          <span>
            Model Registry: <code className="font-mono font-semibold">{perf.model_info.registered_model}</code> •{" "}
            {perf.model_info.algorithm} ({perf.model_info.baseline_version}) •{" "}
            <span className="text-muted-foreground">{perf.model_info.governance_note}</span>
          </span>
        </div>
        <Badge variant="neutral">Read-Only</Badge>
      </div>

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

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          title="Model MAE"
          value={formatNumber(perf.metrics.mae, 2)}
          subtitle="Mean absolute error (units)"
          icon={Gauge}
          accent="navy"
        />
        <KpiCard
          title="Model RMSE"
          value={formatNumber(perf.metrics.rmse, 2)}
          subtitle="Root mean squared error"
          icon={Activity}
          accent="teal"
        />
        <KpiCard
          title="Model WAPE"
          value={formatPercent(perf.metrics.wape, 2)}
          subtitle={`Health: ${mon.summary.health_status}`}
          icon={CheckCircle2}
          accent="teal"
          badgeText={mon.summary.health_status}
          badgeVariant={severityVariant(mon.summary.health_status)}
        />
        <KpiCard
          title="Rollback Events"
          value={formatNumber(rb.summary.total_rollback_events)}
          subtitle={
            rb.summary.verified_events !== null
              ? `${rb.summary.verified_events} verified • ${rb.summary.unverified_events} unverified`
              : "Verification unavailable"
          }
          icon={History}
          accent="amber"
        />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Actual vs Predicted Demand</CardTitle>
            <CardDescription>Validation window comparing observed units against XGBoost forecasts</CardDescription>
          </CardHeader>
          <CardContent>
            {perf.actual_vs_predicted.length > 0 ? (
              <EChartsPanel option={actualVsPredOption} height={290} />
            ) : (
              <EmptyState description="No model prediction validation rows available." />
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Normal vs Simulated Surge</CardTitle>
            <CardDescription>Error comparison across demand regimes</CardDescription>
          </CardHeader>
          <CardContent>
            {mon.surge_comparison.length > 0 ? (
              <EChartsPanel option={surgeOption} height={290} />
            ) : (
              <EmptyState description="No scenario comparison data available." />
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Conditional Retraining Decisions</CardTitle>
            <CardDescription>Logged by 08_model_monitoring / 09_automated_retraining</CardDescription>
          </CardHeader>
          <CardContent>
            {mon.retraining_decisions.length > 0 ? (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Date</TableHead>
                    <TableHead>Scenario</TableHead>
                    <TableHead className="text-right">WAPE</TableHead>
                    <TableHead>Decision</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {mon.retraining_decisions.map((d, i) => (
                    <TableRow key={`${d.date}-${i}`}>
                      <TableCell className="font-mono text-xs">{d.date ?? "—"}</TableCell>
                      <TableCell className="text-xs">{d.scenario}</TableCell>
                      <TableCell className="text-right font-mono text-xs">{formatPercent(d.wape)}</TableCell>
                      <TableCell>
                        <Badge variant={severityVariant(d.decision)}>{d.decision}</Badge>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : (
              <EmptyState description="No retraining decision records available." />
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <CardTitle>Model Rollback Events</CardTitle>
              <Badge variant="neutral">Strict Verification</Badge>
            </div>
            <CardDescription>{rb.verification_note}</CardDescription>
          </CardHeader>
          <CardContent>
            {rb.events.length > 0 ? (
              <div className="space-y-2.5">
                {rb.events.map((ev) => (
                  <div key={ev.event_id} className="rounded-lg border border-border/70 bg-muted/30 p-3 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-semibold">{ev.event_id}</span>
                      <Badge variant={ev.verified ? "low" : "medium"}>
                        {ev.verified ? <CheckCircle2 className="h-3 w-3" /> : <AlertTriangle className="h-3 w-3" />}
                        {ev.verification_status}
                      </Badge>
                    </div>
                    <p className="text-xs font-medium text-foreground">
                      {ev.from_version ?? "Unknown"} → {ev.to_version ?? "Unknown"}
                    </p>
                    <p className="text-xs text-muted-foreground">{ev.trigger_reason ?? "No reason recorded"}</p>
                    {ev.note ? <p className="text-[11px] italic text-muted-foreground">{ev.note}</p> : null}
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState title="No rollback events recorded" description="No rows were returned from pharmashield.gold.rollback_events." />
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
