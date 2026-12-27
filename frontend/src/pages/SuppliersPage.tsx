import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { EChartsOption } from "echarts";
import { CheckCircle2, Clock, Info, ShieldAlert, Truck } from "lucide-react";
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

export function SuppliersPage() {
  const [region, setRegion] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["suppliers", region],
    queryFn: () => api.suppliers({ region }),
  });

  const scatterOption = useMemo<EChartsOption>(() => {
    const recs = data?.records ?? [];
    const colorMap: Record<string, string> = {
      High: "#E11D48",
      Medium: "#F59E0B",
      Low: "#0D9488",
    };
    return {
      tooltip: {
        trigger: "item",
        formatter: (params: any) => {
          const item = params.data.raw;
          return `<b>${item.supplier_id}</b><br/>Lead Time: ${item.lead_time_days}d<br/>On-Time: ${item.on_time_rate_pct}%<br/>Risk: ${item.risk_level}`;
        },
      },
      xAxis: { type: "value", name: "Lead Time (days)", nameLocation: "middle", nameGap: 24 },
      yAxis: { type: "value", name: "On-Time Rate (%)", min: 0, max: 100 },
      grid: { left: 52, right: 24, top: 28, bottom: 44 },
      series: [
        {
          name: "Suppliers",
          type: "scatter",
          symbolSize: 22,
          label: { show: true, position: "top", formatter: "{b}", fontSize: 10 },
          data: recs
            .filter((r) => r.lead_time_days !== null && r.on_time_rate_pct !== null)
            .map((r) => ({
              name: r.supplier_id,
              value: [r.lead_time_days, r.on_time_rate_pct],
              raw: r,
              itemStyle: { color: colorMap[r.risk_level] ?? "#64748B", opacity: 0.9 },
            })),
        },
      ],
    };
  }, [data]);

  if (isLoading) return <PageLoadingSkeleton />;
  if (error) return <ErrorState message={(error as Error).message} onRetry={() => refetch()} />;
  if (!data) return null;
  const hasSupplierRegions = data.records.some((supplier) => supplier.base_region !== null);

  return (
    <div className="space-y-5 page-enter">
      <ModeBanner provenance={data.provenance} warnings={data.warnings} />

      <div className="flex items-start gap-2.5 rounded-xl border border-navy-100 bg-navy-50/70 px-4 py-3 text-xs text-navy-900 dark:border-navy-700 dark:bg-navy-800/50 dark:text-slate-100">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-teal-600" />
        <p>
          Qualification statuses shown here are synthetic prototype metadata only and do{" "}
          <span className="font-semibold">not</span> represent real regulatory audit or CDSCO qualification evidence.
          Risk indicators are computed transparently via the rules listed below.
        </p>
      </div>

      {hasSupplierRegions ? <FilterBar
        showMedicine={false}
        region={region}
        onRegionChange={setRegion}
        onReset={() => setRegion("")}
      /> : null}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          title="Suppliers Tracked"
          value={formatNumber(data.summary.total_suppliers)}
          subtitle="Synthetic vendor network"
          icon={Truck}
          accent="navy"
        />
        <KpiCard
          title="Qualified (Prototype)"
          value={formatNumber(data.summary.qualified_count)}
          subtitle="Metadata flag only"
          icon={CheckCircle2}
          accent="teal"
        />
        <KpiCard
          title="Avg Lead Time"
          value={
            data.summary.avg_lead_time_days !== null
              ? `${data.summary.avg_lead_time_days.toFixed(1)} d`
              : "Unavailable"
          }
          subtitle="Mean replenishment duration"
          icon={Clock}
          accent="slate"
        />
        <KpiCard
          title="Avg On-Time Delivery"
          value={formatPercent(data.summary.avg_on_time_rate_pct)}
          subtitle={`${formatNumber(data.summary.high_risk_suppliers)} high-risk supplier(s)`}
          icon={ShieldAlert}
          accent={data.summary.high_risk_suppliers ? "rose" : "teal"}
        />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Lead Time vs On-Time Delivery Rate</CardTitle>
            <CardDescription>Upper-left indicates lower operational risk; lower-right indicates higher risk</CardDescription>
          </CardHeader>
          <CardContent>
            {data.records.length > 0 ? (
              <EChartsPanel option={scatterOption} height={290} />
            ) : (
              <EmptyState description="No supplier performance data available." />
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Transparent Risk Rules</CardTitle>
            <CardDescription>Deterministic rules applied by the backend risk engine</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {data.risk_rules.map((rule) => (
              <div key={rule.rule_id} className="rounded-lg border border-border/70 bg-muted/35 p-3 space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-foreground">{rule.name}</span>
                  <Badge variant="neutral">{rule.rule_id}</Badge>
                </div>
                <p className="text-[11px] font-mono text-muted-foreground">{rule.condition}</p>
                <p className="text-[10px] text-muted-foreground">{rule.type}</p>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Supplier Reliability Scorecard</CardTitle>
          <CardDescription>Lead time and delivery rates are averaged per supplier. Risk uses the highest source-record severity.</CardDescription>
        </CardHeader>
        <CardContent>
          {data.records.length > 0 ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Supplier ID</TableHead>
                  {hasSupplierRegions ? <TableHead>Base Region</TableHead> : null}
                  <TableHead>Qualification (Proto)</TableHead>
                  <TableHead className="text-right">Lead Time</TableHead>
                  <TableHead className="text-right">On-Time Rate</TableHead>
                  <TableHead>Risk Level</TableHead>
                  <TableHead>Rule Rationale</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.records.map((s) => (
                  <TableRow key={s.supplier_id}>
                    <TableCell className="font-mono font-medium">{s.supplier_id}</TableCell>
                    {hasSupplierRegions ? <TableCell>{s.base_region ?? "—"}</TableCell> : null}
                    <TableCell>
                      <Badge variant={severityVariant(s.qualification_status)}>{s.qualification_status}</Badge>
                    </TableCell>
                    <TableCell className="text-right">
                      {s.lead_time_days !== null ? `${s.lead_time_days.toFixed(0)} d` : "Unavailable"}
                    </TableCell>
                    <TableCell className="text-right font-semibold">{formatPercent(s.on_time_rate_pct)}</TableCell>
                    <TableCell>
                      <Badge variant={severityVariant(s.risk_level)}>{s.risk_level}</Badge>
                    </TableCell>
                    <TableCell className="max-w-xs text-xs text-muted-foreground">
                      {s.risk_reasons.join(". ")}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <EmptyState description="No supplier records match the selected region." />
          )}
          {!hasSupplierRegions ? <p className="mt-3 text-xs text-muted-foreground">The supplier export has medicine-level records without supplier base-region information.</p> : null}
        </CardContent>
      </Card>
    </div>
  );
}
