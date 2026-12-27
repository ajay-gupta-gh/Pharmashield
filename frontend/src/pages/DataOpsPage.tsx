import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import type { EChartsOption } from "echarts";
import { CheckCircle2, Database, ShieldAlert, Table2, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import { formatNumber, formatPercent, severityVariant } from "@/lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EChartsPanel } from "@/components/charts/EChartsPanel";
import { KpiCard } from "@/components/shared/KpiCard";
import { ModeBanner } from "@/components/shared/ModeBanner";
import { EmptyState, ErrorState, PageLoadingSkeleton } from "@/components/shared/States";

export function DataOpsPage() {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["data-quality"],
    queryFn: api.dataQuality,
  });

  const layersOption = useMemo<EChartsOption>(() => {
    const layers = data?.layers ?? [];
    const colors: Record<string, string> = {
      Bronze: "#B45309",
      Quarantine: "#E11D48",
      Silver: "#64748B",
      Gold: "#0D9488",
    };
    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      xAxis: { type: "category", data: layers.map((l) => l.layer) },
      yAxis: { type: "value", name: "Records", nameTextStyle: { fontSize: 10 } },
      series: [
        {
          name: "Record Count",
          type: "bar",
          barMaxWidth: 52,
          data: layers.map((l) => ({
            value: l.records ?? 0,
            itemStyle: { color: colors[l.layer] ?? "#0B1F3A", borderRadius: [6, 6, 0, 0] },
          })),
        },
      ],
    };
  }, [data]);

  const quarantineOption = useMemo<EChartsOption>(() => {
    const reasons = data?.quarantine_reasons ?? [];
    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      grid: { left: 210, right: 32, top: 18, bottom: 42 },
      xAxis: { type: "value", name: "Quarantined Rows", nameLocation: "middle", nameGap: 26, nameTextStyle: { fontSize: 10 } },
      yAxis: {
        type: "category",
        data: reasons.map((r) => r.reason),
        axisLabel: { fontSize: 10, width: 190, overflow: "truncate" },
      },
      series: [
        {
          name: "Quarantined Records",
          type: "bar",
          barMaxWidth: 22,
          itemStyle: { color: "#E11D48", borderRadius: [0, 5, 5, 0] },
          data: reasons.map((r) => r.count),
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

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          title="Bronze Records"
          value={formatNumber(data.summary.bronze_records)}
          subtitle="Raw ingested sales"
          icon={Database}
          accent="navy"
        />
        <KpiCard
          title="Silver Valid Records"
          value={formatNumber(data.summary.silver_valid_records)}
          subtitle={`Pass rate: ${formatPercent(data.summary.validation_pass_rate_pct, 2)}`}
          icon={CheckCircle2}
          accent="teal"
        />
        <KpiCard
          title="Quarantined Records"
          value={formatNumber(data.summary.quarantined_records)}
          subtitle="Isolated validation failures"
          icon={ShieldAlert}
          accent="rose"
        />
        <KpiCard
          title="Unity Catalog Tables"
          value={`${data.summary.tables_healthy} / ${data.summary.tables_expected}`}
          subtitle="Accessible & verified"
          icon={Table2}
          accent="teal"
        />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Medallion Layer Volume</CardTitle>
            <CardDescription>Bronze, Quarantine, Silver, and Gold Delta Lake record distribution</CardDescription>
          </CardHeader>
          <CardContent>
            {data.layers.length > 0 ? (
              <EChartsPanel option={layersOption} height={260} />
            ) : (
              <EmptyState description="Layer counts are currently unavailable." />
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Quarantine Rejection Reasons</CardTitle>
            <CardDescription>Breakdown from pharmashield.quarantine.sales quality gate</CardDescription>
          </CardHeader>
          <CardContent>
            {data.quarantine_reasons.length > 0 ? (
              <EChartsPanel option={quarantineOption} height={260} />
            ) : (
              <EmptyState
                title={data.summary.quarantined_records === 0 ? "No quarantined records" : "Rejection reasons pending"}
                description={data.summary.quarantined_records === 0 ? "The exported quarantine table is empty. All recorded sales passed the validation stage." : "The export needs a rejection-reason column to show this breakdown."}
              />
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Unity Catalog Table Inventory</CardTitle>
          <CardDescription>All 14 expected Delta tables across Bronze, Silver, Quarantine, and Gold schemas</CardDescription>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Table</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Row Count</TableHead>
                <TableHead>Notes</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.tables.map((t) => (
                <TableRow key={t.table}>
                  <TableCell className="font-mono text-xs font-medium">{t.table}</TableCell>
                  <TableCell>
                    {t.exists && !t.error ? (
                      <Badge variant="low">
                        <CheckCircle2 className="h-3 w-3" /> Accessible
                      </Badge>
                    ) : (
                      <Badge variant={severityVariant("critical")}>
                        <XCircle className="h-3 w-3" /> Unavailable
                      </Badge>
                    )}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs">
                    {formatNumber(t.row_count)}
                  </TableCell>
                  <TableCell className="text-xs text-muted-foreground">
                    {t.error ?? (t.columns.length > 0 ? `${t.columns.length} columns inspected` : "Verified")}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </div>
  );
}
