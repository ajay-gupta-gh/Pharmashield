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
  const dateRangeError = dateFrom && dateTo && dateFrom > dateTo
    ? "Start date cannot be later than end date. Adjust the dates or select Reset."
    : null;

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["forecasts", medicine, region, dateFrom, dateTo],
    enabled: !dateRangeError,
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
    const upperSeries = [...hist.map(() => null), ...fcst.map((f) => f.upper_bound ?? f.estimated_upper_bound ?? null)];
    const lowerSeries = [...hist.map(() => null), ...fcst.map((f) => f.lower_bound ?? f.estimated_lower_bound ?? null)];
    const estimated = data?.uncertainty?.status === "available";
    const hasBounds = fcst.some((f) => (f.upper_bound ?? f.estimated_upper_bound) != null && (f.lower_bound ?? f.estimated_lower_bound) != null);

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
          name: estimated ? "Est. upper error band" : "Upper Bound",
          type: "line",
          symbol: "none",
          lineStyle: { color: "rgba(13,148,136,0.35)", width: 1, type: "dotted" },
          data: upperSeries,
        },
        {
          name: estimated ? "Est. lower error band" : "Lower Bound",
          type: "line",
          symbol: "none",
          lineStyle: { color: "rgba(13,148,136,0.35)", width: 1, type: "dotted" },
          data: lowerSeries,
        }
      );
    }

    return {
      tooltip: { trigger: "axis" },
      legend: { type: "scroll", top: 0, left: 0, right: 8, textStyle: { fontSize: 11 } },
      dataZoom: [{ type: "inside" }, { type: "slider", height: 18, bottom: 2 }],
      grid: { left: 52, right: 24, top: hasBounds ? 52 : 34, bottom: 52 },
      xAxis: { type: "category", data: allDates },
      yAxis: { type: "value", name: "Units", nameTextStyle: { fontSize: 10 } },
      series,
    };
  }, [data]);

  const filterControls = (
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
  );

  if (dateRangeError || error) {
    return (
      <div className="space-y-5 page-enter">
        {filterControls}
        {dateRangeError ? (
          <p role="alert" className="rounded-xl border border-amber-500/30 bg-amber-50 p-4 text-sm text-amber-950 dark:bg-amber-950/30 dark:text-amber-100">
            {dateRangeError}
          </p>
        ) : (
          <ErrorState message={(error as Error).message} onRetry={() => refetch()} />
        )}
      </div>
    );
  }
  if (isLoading) return <PageLoadingSkeleton />;
  if (!data) return null;
  const estimatedBounds = data.uncertainty?.status === "available";
  const recursiveReport = data.recursive_validation?.report;
  const hasForecastBounds = data.forecasts.some((forecast) => (forecast.lower_bound ?? forecast.estimated_lower_bound) != null && (forecast.upper_bound ?? forecast.estimated_upper_bound) != null);

  return (
    <div className="space-y-5 page-enter">
      <ModeBanner provenance={data.provenance} warnings={data.warnings} />

      {filterControls}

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
                    {hasForecastBounds ? <TableHead className="text-right">{estimatedBounds ? "Est. Lower" : "Lower Bound"}</TableHead> : null}
                    {hasForecastBounds ? <TableHead className="text-right">{estimatedBounds ? "Est. Upper" : "Upper Bound"}</TableHead> : null}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.forecasts.map((f) => (
                    <TableRow key={f.forecast_date}>
                      <TableCell className="font-mono text-xs">{f.forecast_date}</TableCell>
                      <TableCell className="text-right font-semibold">{formatNumber(f.predicted_demand, 1)}</TableCell>
                      {hasForecastBounds ? <TableCell className="text-right text-muted-foreground">{formatNumber(f.lower_bound ?? f.estimated_lower_bound, 1)}</TableCell> : null}
                      {hasForecastBounds ? <TableCell className="text-right text-muted-foreground">{formatNumber(f.upper_bound ?? f.estimated_upper_bound, 1)}</TableCell> : null}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : (
              <EmptyState description="No 7-day forecast records available." />
            )}
            {data.forecasts.length > 0 && !hasForecastBounds ? (
              <p className="mt-3 text-xs text-muted-foreground">This snapshot contains point forecasts. Prediction intervals require uncertainty estimates from the forecasting pipeline.</p>
            ) : null}
            {estimatedBounds ? (
              <div className="mt-3 space-y-2 rounded-lg border border-amber-500/30 bg-amber-50/60 p-3 text-xs text-amber-950 dark:bg-amber-950/30 dark:text-amber-100">
                <p className="font-semibold">Prototype historical error bands · {data.uncertainty?.target_coverage_pct}% target</p>
                <p>Calibrated {data.uncertainty?.calibration_start} to {data.uncertainty?.calibration_end}. Held-out coverage {formatNumber(data.uncertainty?.historical_coverage_pct, 2)}% across {data.uncertainty?.evaluation_days} later days ({data.uncertainty?.evaluation_start} to {data.uncertainty?.evaluation_end}).</p>
                <p>{data.uncertainty?.note}</p>
                {(data.uncertainty?.historical_coverage_pct ?? 0) < (data.uncertainty?.target_coverage_pct ?? 90) ? <p className="font-semibold">Historical coverage is below target for this selection.</p> : null}
              </div>
            ) : null}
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
      {recursiveReport ? (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle>Seven-Day Recursive Backtest</CardTitle>
              <Badge variant={recursiveReport.gates_passed ? "low" : "medium"}>{recursiveReport.gates_passed ? "Historical coverage gates passed" : "Coverage gates not met"}</Badge>
            </div>
            <CardDescription>Read-only validation run {data.recursive_validation?.run_id} · Baseline version 1</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-xs text-muted-foreground">These aggregate results cover all medicine–region pairs and remain fixed when page filters change. Each evaluation origin occurs after its calibration labels are available.</p>
            <Table aria-label="Recursive backtest coverage">
              <TableHeader><TableRow><TableHead>Horizon</TableHead><TableHead className="text-right">Coverage / 90% Target</TableHead><TableHead className="text-right">Aggregate WAPE</TableHead><TableHead className="text-right">Evaluation Origins</TableHead><TableHead>Result</TableHead></TableRow></TableHeader>
              <TableBody>{recursiveReport.horizons.map((horizon) => <TableRow key={horizon.horizon_day}>
                <TableCell>Day {horizon.horizon_day}</TableCell>
                <TableCell className="text-right">{horizon.coverage_pct === undefined ? "Insufficient history" : `${horizon.coverage_pct.toFixed(2)}%`}</TableCell>
                <TableCell className="text-right">{horizon.wape_pct == null ? "—" : `${horizon.wape_pct.toFixed(2)}%`}</TableCell>
                <TableCell className="text-right">{horizon.evaluation_origins ?? "—"}</TableCell>
                <TableCell><Badge variant={horizon.status === "PASSED" ? "low" : "medium"}>{horizon.status.split("_").join(" ")}</Badge></TableCell>
              </TableRow>)}</TableBody>
            </Table>
            <p className="text-xs text-muted-foreground">{recursiveReport.limitations}</p>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
