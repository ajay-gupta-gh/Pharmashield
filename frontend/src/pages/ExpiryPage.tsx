import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { EChartsOption } from "echarts";
import { CalendarX2, Clock, PackageX, ShieldAlert } from "lucide-react";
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

export function ExpiryPage() {
  const [medicine, setMedicine] = useState("");
  const [region, setRegion] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["expiry", medicine, region],
    queryFn: () => api.expiry({ medicine, region }),
  });

  const bucketOption = useMemo<EChartsOption>(() => {
    const buckets = data?.buckets ?? [];
    const palette = ["#E11D48", "#F97316", "#F59E0B", "#10B981"];
    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      xAxis: { type: "category", data: buckets.map((b) => b.bucket) },
      yAxis: { type: "value", name: "Units at Risk", nameTextStyle: { fontSize: 10 } },
      series: [
        {
          name: "Units at Risk",
          type: "bar",
          barMaxWidth: 52,
          data: buckets.map((b, i) => ({
            value: b.units_at_risk,
            itemStyle: { color: palette[i % palette.length], borderRadius: [6, 6, 0, 0] },
          })),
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
          title="Batches Monitored"
          value={formatNumber(data.summary.batches_monitored)}
          subtitle="Tracked synthetic lots"
          icon={CalendarX2}
          accent="navy"
        />
        <KpiCard
          title="Total Units at Risk"
          value={formatNumber(data.summary.total_units_at_risk)}
          subtitle="Across expiry buckets"
          icon={PackageX}
          accent="amber"
        />
        <KpiCard
          title="Critical (<= 30 Days)"
          value={formatNumber(data.summary.critical_batches_30d)}
          subtitle="Relative to simulation ref date"
          icon={ShieldAlert}
          accent="rose"
          badgeText="FEFO Review"
          badgeVariant="critical"
        />
        <KpiCard
          title="High (31-60 Days)"
          value={formatNumber(data.summary.high_batches_60d)}
          subtitle="Plan priority dispatch"
          icon={Clock}
          accent="amber"
        />
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Expiry Risk Distribution by Horizon Bucket</CardTitle>
          <CardDescription>Units grouped by days remaining relative to simulation reference date</CardDescription>
        </CardHeader>
        <CardContent>
          {data.buckets.length > 0 ? (
            <EChartsPanel option={bucketOption} height={280} />
          ) : (
            <EmptyState description="No expiry bucket data available." />
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Batch-Level Expiry Watchlist</CardTitle>
          <CardDescription>Sorted by soonest expiry date first</CardDescription>
        </CardHeader>
        <CardContent>
          {data.records.length > 0 ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Batch ID</TableHead>
                  <TableHead>Medicine ID</TableHead>
                  <TableHead>Region</TableHead>
                  <TableHead>Warehouse</TableHead>
                  <TableHead>Expiry Date</TableHead>
                  <TableHead className="text-right">Days Left</TableHead>
                  <TableHead className="text-right">Units at Risk</TableHead>
                  <TableHead>Risk Level</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.records.map((r) => (
                  <TableRow key={r.batch_id}>
                    <TableCell className="font-mono text-xs">{r.batch_id}</TableCell>
                    <TableCell className="font-mono font-medium">{r.medicine_id ?? "Unavailable"}</TableCell>
                    <TableCell>{r.region ?? "Unavailable"}</TableCell>
                    <TableCell className="font-mono text-xs">{r.warehouse_id ?? "—"}</TableCell>
                    <TableCell className="font-mono text-xs">{r.expiry_date ?? "Unavailable"}</TableCell>
                    <TableCell className="text-right font-semibold">{formatNumber(r.days_to_expiry)}</TableCell>
                    <TableCell className="text-right">{formatNumber(r.units_at_risk)}</TableCell>
                    <TableCell>
                      <Badge variant={severityVariant(r.risk_level)}>{r.risk_level}</Badge>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <EmptyState description="No batch expiry records match the selected filters." />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
