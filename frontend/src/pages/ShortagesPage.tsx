import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { EChartsOption } from "echarts";
import { AlertOctagon, AlertTriangle, Info, PackageMinus } from "lucide-react";
import { api } from "@/lib/api";
import { formatNumber, severityVariant } from "@/lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EChartsPanel } from "@/components/charts/EChartsPanel";
import { KpiCard } from "@/components/shared/KpiCard";
import { ModeBanner } from "@/components/shared/ModeBanner";
import { FilterBar } from "@/components/shared/FilterBar";
import { EmptyState, ErrorState, PageLoadingSkeleton } from "@/components/shared/States";

export function ShortagesPage() {
  const [medicine, setMedicine] = useState("");
  const [region, setRegion] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["shortages", medicine, region],
    queryFn: () => api.shortages({ medicine, region }),
  });

  const byRegionOption = useMemo<EChartsOption>(() => {
    const rows = data?.by_region ?? [];
    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      xAxis: { type: "category", data: rows.map((r) => r.region) },
      yAxis: { type: "value", name: "Peak Deficit Units", nameTextStyle: { fontSize: 10 } },
      series: [
        {
          name: "Peak Shortage Units",
          type: "bar",
          barMaxWidth: 42,
          itemStyle: { color: "#E11D48", borderRadius: [6, 6, 0, 0] },
          data: rows.map((r) => r.shortage_qty),
        },
      ],
    };
  }, [data]);

  const bySeverityOption = useMemo<EChartsOption>(() => {
    const rows = data?.by_severity ?? [];
    const colorMap: Record<string, string> = {
      Critical: "#E11D48",
      High: "#F97316",
      Medium: "#F59E0B",
      Low: "#10B981",
    };
    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      xAxis: { type: "category", data: rows.map((r) => r.severity) },
      yAxis: { type: "value", name: "Unique Alerts", minInterval: 1, nameTextStyle: { fontSize: 10 } },
      series: [
        {
          name: "SKU-Region Alerts",
          type: "bar",
          barMaxWidth: 42,
          data: rows.map((r) => ({
            value: r.count,
            itemStyle: { color: colorMap[r.severity] ?? "#64748B", borderRadius: [6, 6, 0, 0] },
          })),
        },
      ],
    };
  }, [data]);

  if (isLoading) return <PageLoadingSkeleton />;
  if (error) return <ErrorState message={(error as Error).message} onRetry={() => refetch()} />;
  if (!data) return null;
  const hasRiskScores = data.records.some((record) => record.risk_score !== null);

  return (
    <div className="space-y-5 page-enter">
      <ModeBanner provenance={data.provenance} warnings={data.warnings} />

      <div className="flex items-start gap-2.5 rounded-xl border border-teal-600/25 bg-teal-50/60 px-4 py-3 text-xs text-teal-950 dark:border-teal-500/30 dark:bg-teal-950/30 dark:text-teal-100">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-teal-700 dark:text-teal-400" />
        <p>
          <span className="font-semibold">Cumulative shortage methodology: </span>
          {data.methodology_note}
        </p>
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
          title="Unique SKU-Region Alerts"
          value={formatNumber(data.summary.unique_sku_region_alerts)}
          subtitle={`From ${formatNumber(data.summary.raw_horizon_rows)} horizon rows`}
          icon={AlertTriangle}
          accent="rose"
        />
        <KpiCard
          title="Peak Shortage Units"
          value={formatNumber(data.summary.total_peak_shortage_units, 1)}
          subtitle="Deduplicated across forecast horizon"
          icon={PackageMinus}
          accent="rose"
        />
        <KpiCard
          title="Critical Alerts"
          value={formatNumber(data.summary.critical_alerts)}
          subtitle="Immediate review priority"
          icon={AlertOctagon}
          accent="rose"
          badgeText="Advisory"
          badgeVariant="critical"
        />
        <KpiCard
          title="High Severity Alerts"
          value={formatNumber(data.summary.high_alerts)}
          subtitle="Monitor replenishment & transfers"
          icon={AlertTriangle}
          accent="amber"
        />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Peak Projected Shortage by Region</CardTitle>
            <CardDescription>Aggregated once per unique (medicine_id, region) pair</CardDescription>
          </CardHeader>
          <CardContent>
            {data.by_region.length > 0 ? (
              <EChartsPanel option={byRegionOption} height={260} />
            ) : (
              <EmptyState description="No regional shortage totals available." />
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Alerts by Risk Severity</CardTitle>
            <CardDescription>Rule-based severity across deficit quantity and days until shortage</CardDescription>
          </CardHeader>
          <CardContent>
            {data.by_severity.length > 0 ? (
              <EChartsPanel option={bySeverityOption} height={260} />
            ) : (
              <EmptyState description="No severity breakdown available." />
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Projected Shortage Risk Ledger</CardTitle>
          <CardDescription>Horizon-level rows flagged as cumulative deficit relative to available stock</CardDescription>
        </CardHeader>
        <CardContent>
          {data.records.length > 0 ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Medicine ID</TableHead>
                  <TableHead>Region</TableHead>
                  <TableHead>Expected Shortage Date</TableHead>
                  <TableHead className="text-right">Available Ref</TableHead>
                  <TableHead className="text-right">Cumulative Shortage Qty</TableHead>
                  {hasRiskScores ? <TableHead className="text-right">Risk Score</TableHead> : null}
                  <TableHead>Severity</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.records.slice(0, 100).map((row, idx) => (
                  <TableRow key={`${row.medicine_id}-${row.region}-${row.expected_shortage_date}-${idx}`}>
                    <TableCell className="font-mono font-medium">{row.medicine_id ?? "Unavailable"}</TableCell>
                    <TableCell>{row.region ?? "Unavailable"}</TableCell>
                    <TableCell className="font-mono text-xs">{row.expected_shortage_date ?? "Unavailable"}</TableCell>
                    <TableCell className="text-right">{formatNumber(row.available_stock_ref, 0)}</TableCell>
                    <TableCell className="text-right font-semibold text-rose-600 dark:text-rose-400">
                      {formatNumber(row.shortage_qty, 1)}
                    </TableCell>
                    {hasRiskScores ? <TableCell className="text-right font-mono text-xs">
                      {row.risk_score !== null ? row.risk_score.toFixed(2) : "—"}
                    </TableCell> : null}
                    <TableCell>
                      <Badge variant={severityVariant(row.severity)}>{row.severity}</Badge>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <EmptyState title="No shortages projected" description="No shortage risk rows match your current filter selection." />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
