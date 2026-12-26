import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { EChartsOption } from "echarts";
import { CalendarClock, Flame, TrendingUp, Zap } from "lucide-react";
import { api } from "@/lib/api";
import { formatNumber } from "@/lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EChartsPanel } from "@/components/charts/EChartsPanel";
import { KpiCard } from "@/components/shared/KpiCard";
import { ModeBanner } from "@/components/shared/ModeBanner";
import { FilterBar } from "@/components/shared/FilterBar";
import { EmptyState, ErrorState, PageLoadingSkeleton } from "@/components/shared/States";

export function ForecastingPage() {
  const [medicine, setMedicine] = useState("");
  const [region, setRegion] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["forecasts", medicine, region, dateFrom, dateTo],
    queryFn: () =>
      api.forecasts({
        medicine,
        region,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      }),
  });

  const chartOption = useMemo<EChartsOption>(() => {
    const hist = data?.historical ?? [];
    const fcst = data?.forecasts ?? [];
    const allDates = [...hist.map((h) => h.date), ...fcst.map((f) => f.forecast_date)];
    const histSeries = [...hist.map((h) => h.actual_demand), ...fcst.map(() => null)];
    const fcstSeries = [...hist.map(() => null), ...fcst.map((f) => f.predicted_demand)];
    const upperSeries = [...hist.map(() => null), ...fcst.map((f) => f.upper_bound)];
    const lowerSeries = [...hist.map(() => null), ...fcst.map((f) => f.lower_bound)];
    const hasBounds = fcst.some((f) => f.upper_bound !== null && f.lower_bound !== null);

    const series: EChartsOption["series"] = [
      {
        name: "Historical Actual",
        type: "line",
        smooth: true,
        symbol: "none",
        lineStyle: { color: "#0B1F3A", width: 2.2 },
        data: histSeries,
      },
      {
        name: "7-Day Forecast",
        type: "line",
        smooth: true,
        symbol: "circle",
        symbolSize: 6,
        lineStyle: { color: "#0D9488", width: 2.5, type: "dashed" },
        itemStyle: { color: "#0D9488" },
        data: fcstSeries,
      },
    ];

    if (hasBounds) {
      series.push(
        {
          name: "Upper Bound",
          type: "line",
          symbol: "none",
          lineStyle: { color: "rgba(13,148,136,0.35)", width: 1, type: "dotted" },
          data: upperSeries,
        },
        {
          name: "Lower Bound",
          type: "line",
          symbol: "none",
          lineStyle: { color: "rgba(13,148,136,0.35)", width: 1, type: "dotted" },
          data: lowerSeries,
        }
      );
    }

    return {
      tooltip: { trigger: "axis" },
      legend: { top: 0, right: 8, textStyle: { fontSize: 11 } },
      dataZoom: [{ type: "inside" }, { type: "slider", height: 18, bottom: 2 }],
      grid: { left: 52, right: 24, top: 34, bottom: 52 },
      xAxis: { type: "category", data: allDates },
      yAxis: { type: "value", name: "Units", nameTextStyle: { fontSize: 10 } },
      series,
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
        dateFrom={dateFrom}
        dateTo={dateTo}
        showDates
        onMedicineChange={setMedicine}
        onRegionChange={setRegion}
        onDateFromChange={setDateFrom}
        onDateToChange={setDateTo}
        onReset={() => {
          setMedicine("");
          setRegion("");
          setDateFrom("");
          setDateTo("");
        }}
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          title="7-Day Forecast Total"
          value={formatNumber(data.summary.total_7d_predicted_demand, 1)}
          subtitle={data.summary.forecast_window ?? "Forecast dates unavailable"}
          icon={TrendingUp}
          accent="teal"
        />
        <KpiCard
          title="Historical Daily Avg"
          value={formatNumber(data.summary.historical_avg_daily_demand, 1)}
          subtitle="Units / day in displayed window"
          icon={Zap}
          accent="navy"
        />
        <KpiCard
          title="Simulation Reference"
          value={data.summary.reference_date ?? "Unavailable"}
          subtitle="Historical reference date (not today)"
          icon={CalendarClock}
          accent="slate"
        />
        <KpiCard
          title="Demand Surge Alerts"
          value={formatNumber(data.summary.surge_alerts_count)}
          subtitle="Pairs >= +25% vs baseline"
          icon={Flame}
          accent="amber"
          badgeText="Rule: +25%"
          badgeVariant={data.summary.surge_alerts_count ? "high" : "low"}
        />
      </div>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle>Historical vs Predicted 7-Day Demand</CardTitle>
              <CardDescription>{data.summary.model_name}</CardDescription>
            </div>
            {data.summary.reference_date ? (
              <Badge variant="neutral">Forecasts start after {data.summary.reference_date}</Badge>
            ) : null}
          </div>
        </CardHeader>
        <CardContent>
          {data.historical.length > 0 || data.forecasts.length > 0 ? (
            <EChartsPanel option={chartOption} height={340} />
          ) : (
            <EmptyState description="No historical or forecast records match your current filter selection." />
          )}
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>7-Day Forecast Schedule</CardTitle>
            <CardDescription>Daily predicted units relative to simulation reference date</CardDescription>
          </CardHeader>
          <CardContent>
            {data.forecasts.length > 0 ? (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Forecast Date</TableHead>
                    <TableHead className="text-right">Predicted Units</TableHead>
                    <TableHead className="text-right">Lower Bound</TableHead>
                    <TableHead className="text-right">Upper Bound</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.forecasts.map((f) => (
                    <TableRow key={f.forecast_date}>
                      <TableCell className="font-mono text-xs">{f.forecast_date}</TableCell>
                      <TableCell className="text-right font-semibold">{formatNumber(f.predicted_demand, 1)}</TableCell>
                      <TableCell className="text-right text-muted-foreground">{formatNumber(f.lower_bound, 1)}</TableCell>
                      <TableCell className="text-right text-muted-foreground">{formatNumber(f.upper_bound, 1)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : (
              <EmptyState description="No 7-day forecast records available." />
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Detected Demand Surge Signals</CardTitle>
            <CardDescription>Advisory detection where 7-day forecast exceeds baseline by 25%+</CardDescription>
          </CardHeader>
          <CardContent>
            {data.demand_surge_alerts.length > 0 ? (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Medicine ID</TableHead>
                    <TableHead>Region</TableHead>
                    <TableHead className="text-right">Baseline / d</TableHead>
                    <TableHead className="text-right">Forecast / d</TableHead>
                    <TableHead className="text-right">Delta</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.demand_surge_alerts.map((s) => (
                    <TableRow key={`${s.medicine_id}-${s.region}`}>
                      <TableCell className="font-mono font-medium">{s.medicine_id}</TableCell>
                      <TableCell>{s.region}</TableCell>
                      <TableCell className="text-right">{formatNumber(s.baseline_daily_avg, 1)}</TableCell>
                      <TableCell className="text-right font-semibold">{formatNumber(s.forecast_daily_avg, 1)}</TableCell>
                      <TableCell className="text-right">
                        <Badge variant="high">+{s.change_pct.toFixed(1)}%</Badge>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : (
              <EmptyState title="No demand surges detected" description="All filtered SKU-region forecasts are within +25% of baseline." />
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
