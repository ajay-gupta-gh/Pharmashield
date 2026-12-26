import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { EChartsOption } from "echarts";
import { ArrowLeftRight, ArrowRight, ClipboardCheck, PackageCheck, ShieldCheck } from "lucide-react";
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

export function TransfersPage() {
  const [medicine, setMedicine] = useState("");
  const [region, setRegion] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["transfers", medicine, region],
    queryFn: () => api.transfers({ medicine, region }),
  });

  const flowOption = useMemo<EChartsOption>(() => {
    const flows = data?.flow_matrix ?? [];
    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      grid: { left: 165, right: 32, top: 18, bottom: 42 },
      xAxis: { type: "value", name: "Units", nameLocation: "middle", nameGap: 26, nameTextStyle: { fontSize: 10 } },
      yAxis: {
        type: "category",
        data: flows.map((f) => `${f.source_region} → ${f.destination_region}`),
        axisLabel: { fontSize: 11 },
      },
      series: [
        {
          name: "Recommended Transfer Qty",
          type: "bar",
          barMaxWidth: 26,
          itemStyle: { color: "#0D9488", borderRadius: [0, 6, 6, 0] },
          data: flows.map((f) => f.transfer_qty),
        },
      ],
    };
  }, [data]);

  if (isLoading) return <PageLoadingSkeleton />;
  if (error) return <ErrorState message={(error as Error).message} onRetry={() => refetch()} />;
  if (!data) return null;

  return (
    <div className="space-y-5 page-enter">
      <ModeBanner provenance={data.provenance} warnings={data.warnings} />

      <div className="flex items-center gap-2.5 rounded-xl border border-navy-100 bg-navy-50/70 px-4 py-3 text-xs text-navy-900 dark:border-navy-700 dark:bg-navy-800/50 dark:text-slate-100">
        <ShieldCheck className="h-4 w-4 shrink-0 text-teal-600" />
        <p>
          <span className="font-semibold">Advisory Recommendations Only: </span>
          No inventory transfers are executed from this interface. All proposed redistributions require human supply-chain approval.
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

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KpiCard
          title="Recommended Transfers"
          value={formatNumber(data.summary.recommended_transfers)}
          subtitle="Inter-regional rebalance proposals"
          icon={ArrowLeftRight}
          accent="teal"
        />
        <KpiCard
          title="Total Proposed Units"
          value={formatNumber(data.summary.total_recommended_units)}
          subtitle="Units pending review"
          icon={PackageCheck}
          accent="navy"
        />
        <KpiCard
          title="Pending Human Approval"
          value={formatNumber(data.summary.pending_approval_count)}
          subtitle="Read-only advisory queue"
          icon={ClipboardCheck}
          accent="amber"
          badgeText="Approval Required"
          badgeVariant="medium"
        />
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Recommended Transfer Corridors</CardTitle>
          <CardDescription>Source region to destination region proposed unit volume</CardDescription>
        </CardHeader>
        <CardContent>
          {data.flow_matrix.length > 0 ? (
            <EChartsPanel option={flowOption} height={Math.max(200, data.flow_matrix.length * 46)} />
          ) : (
            <EmptyState description="No inter-regional transfer corridors recommended for the selected filters." />
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Transfer Recommendation Queue</CardTitle>
          <CardDescription>Source/destination pairs with pending approval governance status</CardDescription>
        </CardHeader>
        <CardContent>
          {data.records.length > 0 ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Transfer ID</TableHead>
                  <TableHead>Medicine ID</TableHead>
                  <TableHead>Route</TableHead>
                  <TableHead className="text-right">Recommended Qty</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Rationale</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.records.map((r) => (
                  <TableRow key={r.transfer_id}>
                    <TableCell className="font-mono text-xs">{r.transfer_id}</TableCell>
                    <TableCell className="font-mono font-medium">{r.medicine_id ?? "Unavailable"}</TableCell>
                    <TableCell>
                      <div className="flex items-center gap-1.5 text-xs font-medium">
                        <span>{r.source_region ?? "—"}</span>
                        <ArrowRight className="h-3.5 w-3.5 text-teal-600" />
                        <span>{r.destination_region ?? "—"}</span>
                      </div>
                      {r.source_warehouse || r.destination_warehouse ? (
                        <p className="text-[11px] font-mono text-muted-foreground">
                          {r.source_warehouse ?? "—"} → {r.destination_warehouse ?? "—"}
                        </p>
                      ) : null}
                    </TableCell>
                    <TableCell className="text-right font-semibold">{formatNumber(r.recommended_transfer_qty)}</TableCell>
                    <TableCell>
                      <Badge variant={severityVariant(r.approval_status)}>{r.approval_status}</Badge>
                    </TableCell>
                    <TableCell className="max-w-xs text-xs text-muted-foreground">
                      {r.rationale ?? "Derived from inventory imbalance table"}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <EmptyState description="No transfer recommendations available for the current filters." />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
