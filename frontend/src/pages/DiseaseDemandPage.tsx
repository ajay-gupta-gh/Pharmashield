import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { EChartsOption } from "echarts";
import { Activity, ArrowUpRight, BookOpen, CalendarDays, Database, FlaskConical, MapPin, ShieldAlert } from "lucide-react";
import { api } from "@/lib/api";
import { formatNumber } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { KpiCard } from "@/components/shared/KpiCard";
import { EmptyState, ErrorState, PageLoadingSkeleton } from "@/components/shared/States";
import { EChartsPanel } from "@/components/charts/EChartsPanel";

export function DiseaseDemandPage() {
  const [region, setRegion] = useState("Mumbai");
  const [disease, setDisease] = useState("Acute diarrhoeal disease");
  const [medicine, setMedicine] = useState("");
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["disease-demand", region, disease, medicine], queryFn: () => api.diseaseDemand({ region, disease, medicine }) });
  const historyChart = useMemo<EChartsOption>(() => ({
    tooltip: { trigger: "axis", formatter: (items: any) => {
      const index = items[0]?.dataIndex ?? 0; const row = data?.history[index];
      return `Week ${row?.week}: ${row?.reported_event_cases == null ? "Incidence unknown; no matching extracted event" : `${row.reported_event_cases} cases in extracted outbreak events`}`;
    } },
    grid: { left: 48, right: 16, top: 26, bottom: 48 },
    xAxis: { type: "category", data: data?.history.map(r => `W${r.week}`) ?? [], axisLabel: { interval: 7 } },
    yAxis: { type: "value", name: "Reported cases", minInterval: 1 },
    series: [{ type: "bar", name: "Official event cases", data: data?.history.map(r => r.reported_event_cases) ?? [], itemStyle: { color: "#0D9488", borderRadius: [5, 5, 0, 0] }, barMinHeight: 3 }],
  }), [data]);
  const forecastChart = useMemo<EChartsOption>(() => ({
    tooltip: { trigger: "axis" }, legend: { top: 0, type: "scroll" },
    grid: { left: 48, right: 20, top: 48, bottom: 42 },
    xAxis: { type: "category", data: data?.forecasts.map(r => r.date) ?? [] }, yAxis: { type: "value", name: "Synthetic units" },
    series: [{ name: "Sales-only experiment", type: "line", data: data?.forecasts.map(r => r.sales_only_units) ?? [], lineStyle: { color: "#64748B", type: "dashed" }, itemStyle: { color: "#64748B" } },
      { name: "Outbreak-context experiment", type: "line", data: data?.forecasts.map(r => r.outbreak_context_units) ?? [], lineStyle: { color: "#0D9488", width: 3 }, itemStyle: { color: "#0D9488" } }],
  }), [data]);
  if (isLoading) return <PageLoadingSkeleton />;
  if (error) return <ErrorState message={(error as Error).message} onRetry={() => refetch()} />;
  if (!data) return null;
  const comparison = data.model_comparison.selected_region;
  const available = data.available_diseases_by_region[region] ?? [];
  const selectedMedicine = data.medicines.find(r => r.medicine_id === data.medicine);
  const forecastTotal = data.forecasts.reduce((total, row) => total + row.outbreak_context_units, 0);
  return <div className="space-y-5 page-enter">
    <section className="relative overflow-hidden rounded-2xl border border-teal-400/20 bg-navy-900 p-5 text-white sm:p-7">
      <div className="pointer-events-none absolute -right-10 -top-16 h-64 w-64 rounded-full bg-teal-400/10 blur-3xl" />
      <div className="relative flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-2xl"><p className="flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.2em] text-teal-300"><FlaskConical className="h-4 w-4" />Research workspace</p>
          <h2 className="mt-3 text-2xl font-semibold tracking-tight">Disease signals. Demand context.</h2>
          <p className="mt-2 text-sm leading-relaxed text-slate-300">Explore official outbreak reports alongside an isolated medicine-sales experiment. Learn what the data supports—and where evidence is still missing.</p>
        </div>
        <div className="flex flex-wrap gap-2"><Badge variant="teal">Official outbreak records</Badge><Badge variant="medium">Synthetic sales</Badge><Badge variant="neutral">No clinical mapping</Badge></div>
      </div>
      <p className="relative mt-5 border-t border-white/10 pt-4 text-xs leading-relaxed text-slate-300">Generic medicine names come from NLEM 2022. DEMO SKU assignments and sales are fictional. A disease filter supplies statistical context; it does not select or recommend a treatment.</p>
    </section>

    <Card><CardContent className="grid gap-4 p-4 sm:grid-cols-3">
      <label className="space-y-1.5 text-xs font-medium">Region<Select aria-label="Disease region" value={region} className="w-full" onChange={e => { const next = e.target.value; setRegion(next); setDisease(data.available_diseases_by_region[next]?.[0] ?? disease); }}>
        {data.regions.map(value => <option key={value}>{value}</option>)}
      </Select></label>
      <label className="space-y-1.5 text-xs font-medium">Disease / reported illness<Select aria-label="Disease" value={disease} className="w-full" onChange={e => setDisease(e.target.value)}>
        {data.diseases.map(value => <option key={value} value={value}>{value}{available.includes(value) ? "" : " — no matched record"}</option>)}
      </Select></label>
      <label className="space-y-1.5 text-xs font-medium">Illustrative medicine SKU<Select aria-label="Disease medicine" value={data.medicine ?? ""} className="w-full" onChange={e => setMedicine(e.target.value)}>
        {data.medicines.map(value => <option key={value.medicine_id} value={value.medicine_id}>{value.generic_name} · {value.medicine_id}</option>)}
      </Select></label>
    </CardContent></Card>

    <div className="rounded-xl border border-amber-500/30 bg-amber-50/70 p-4 text-xs leading-relaxed text-amber-950 dark:bg-amber-950/20 dark:text-amber-100"><div className="flex items-start gap-2"><ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" /><p><strong>Experimental, not production validated.</strong> Only {data.summary.official_events_all_regions} unique matching events were found across the three target regions in {data.summary.reports_downloaded} downloaded reports. Missing district mentions are unknown incidence, not zero cases. Synthetic sales cannot establish a real disease-to-sales relationship.</p></div></div>

    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <KpiCard title="Matched official events" value={formatNumber(data.summary.selected_events)} subtitle={`${disease} · ${region}`} icon={Activity} accent="teal" />
      <KpiCard title="Reported event cases" value={data.summary.selected_reported_cases == null ? "Unknown" : formatNumber(data.summary.selected_reported_cases)} subtitle="Selected extracted events; not total city cases" icon={MapPin} accent="navy" />
      <KpiCard title="Report weeks reviewed" value={`${data.summary.report_weeks_reviewed}/${data.summary.expected_weeks}`} subtitle={`${data.provenance.outbreak_year} · document coverage only`} icon={CalendarDays} accent="slate" />
      <KpiCard title="7-day experimental demand" value={data.forecasts.length ? formatNumber(forecastTotal, 1) : "Unavailable"} subtitle={data.provenance.reference_date ? `Historical origin ${data.provenance.reference_date}` : "Training artifact unavailable"} icon={FlaskConical} accent="amber" />
    </div>

    <div className="grid gap-5 lg:grid-cols-2">
      <Card><CardHeader><CardTitle>Official outbreak history</CardTitle><CardDescription>Cases in first extracted report per outbreak ID. Empty weeks are unknown, never fabricated.</CardDescription></CardHeader><CardContent>
        {data.events.length ? <EChartsPanel option={historyChart} height={285} /> : <EmptyState title="No matching official record" description="This extraction has no matching district/disease event. It does not establish that no disease occurred." />}
        <p className="mt-3 text-[11px] leading-relaxed text-muted-foreground">Geography: {data.provenance.geography}. Retrieved {data.provenance.retrieved_at?.slice(0, 10) ?? "unknown"}.</p>
      </CardContent></Card>
      <Card><CardHeader><CardTitle>Medicine demand by disease context</CardTitle><CardDescription>{selectedMedicine?.generic_name ?? "Select a demo SKU"} · {region} · synthetic units, not patients</CardDescription></CardHeader><CardContent>
        {data.forecasts.length ? <EChartsPanel option={forecastChart} height={285} /> : <EmptyState title={data.status === "not_available_at_forecast_origin" ? "Report arrived after the forecast origin" : "Insufficient aligned evidence"} description={data.status === "not_available_at_forecast_origin" ? "This outbreak is visible in retrospective history, but its source was unavailable at the historical forecast cutoff. It is excluded to prevent future-data leakage." : "A matching official event, valid trained artifact and matching sales snapshot are required. No disease-specific forecast is invented."} />}
        <p className="mt-3 text-[11px] leading-relaxed text-muted-foreground">No new reports after the forecast origin are assumed. This forecasts conditional sales, not future disease cases. Prediction intervals are not calibrated.</p>
      </CardContent></Card>
    </div>

    <Card><CardHeader><CardTitle>Did outbreak context improve the experiment?</CardTitle><CardDescription>Matched XGBoost settings; seven-day recursive forecasts at fixed, nonoverlapping historical origins. Scores use synthetic sales.</CardDescription></CardHeader><CardContent>
      {comparison ? <><div className="grid gap-4 sm:grid-cols-3"><div className="rounded-xl border border-border p-4"><p className="text-xs text-muted-foreground">Sales-only WAPE</p><p className="mt-2 text-2xl font-semibold">{comparison.baseline.wape == null ? "Unknown" : `${comparison.baseline.wape.toFixed(2)}%`}</p></div><div className="rounded-xl border border-border p-4"><p className="text-xs text-muted-foreground">Outbreak-context WAPE</p><p className="mt-2 text-2xl font-semibold">{comparison.augmented.wape == null ? "Unknown" : `${comparison.augmented.wape.toFixed(2)}%`}</p></div><div className="rounded-xl border border-border p-4"><p className="text-xs text-muted-foreground">Outbreak-exposed evaluation rows</p><p className="mt-2 text-2xl font-semibold">{formatNumber(comparison.exposed_evaluation_rows)}</p></div></div><p className="mt-4 text-xs text-muted-foreground">Scope: all demo medicine SKUs in {region}; these are not metrics for the single selected medicine. {comparison.exposed_evaluation_rows === 0 ? "No exposed evaluation rows: disease benefit cannot be assessed in this region." : "Sparse events and synthetic targets prevent real-world validation."} No existing registered model is promoted.</p></> : <EmptyState title="No disease experiment available" description="The importer found no observations for this illness, or local training has not produced a compatible artifact." />}
      <details className="mt-4 rounded-lg border border-border p-3 text-xs"><summary className="cursor-pointer font-medium">Features, validation windows & assumptions</summary><div className="mt-3 space-y-2 leading-relaxed text-muted-foreground"><p><strong>Sales inputs:</strong> {data.model_comparison.base_features.join(", ") || "Unavailable"}.</p><p><strong>Added outbreak inputs:</strong> {data.model_comparison.outbreak_features.join(", ") || "Unavailable"}.</p><p><strong>Evaluation origins:</strong> {data.model_comparison.evaluation?.origins.join(", ") ?? "Unavailable"}.</p><p>{data.provenance.availability_policy}</p><p>{data.provenance.sales_source_note}</p></div></details>
      {data.model_comparison.all_regions && <p className="mt-3 rounded-lg bg-secondary p-3 text-xs leading-relaxed text-muted-foreground">All-region relative error improvement: {data.model_comparison.all_regions.improvement_pct?.toFixed(3) ?? "unknown"}%. {data.model_comparison.all_regions.material_improvement ? "Meets the study's numeric comparison gate, but real-world validation is still missing." : "Below the existing 5% prototype comparison gate; sales-only remains the experiment reference."} Exposed rows count SKU/day observations, not independent outbreaks.</p>}
    </CardContent></Card>

    <Card><CardHeader><CardTitle>Source records & audit trail</CardTitle><CardDescription>Unique IDs prevent repeat reports being counted as new outbreaks. Links open the original PDF page.</CardDescription></CardHeader><CardContent>
      {data.events.length ? <Table><TableHeader><TableRow><TableHead>Outbreak / district</TableHead><TableHead>Onset</TableHead><TableHead>Reported cases</TableHead><TableHead>Assumed available</TableHead><TableHead>Source</TableHead></TableRow></TableHeader><TableBody>{data.events.map(row => <TableRow key={row.event_id}><TableCell><span className="block font-mono text-[11px]">{row.event_id}</span><span className="text-[11px] text-muted-foreground">{row.district}</span></TableCell><TableCell>{row.onset_date}</TableCell><TableCell>{row.reported_cases}</TableCell><TableCell>{row.assumed_available_at}</TableCell><TableCell><a href={`${row.source_url}#page=${row.source_page}`} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-teal-700 dark:text-teal-300">IDSP · p{row.source_page}<ArrowUpRight className="h-3 w-3" /></a></TableCell></TableRow>)}</TableBody></Table> : <p className="text-xs text-muted-foreground">No record is generated to fill this gap.</p>}
      <div className="mt-4 flex flex-wrap gap-3">{data.sources.map(source => <a key={source.url} href={source.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 text-xs text-teal-700 dark:text-teal-300"><BookOpen className="h-3.5 w-3.5" />{source.label}<ArrowUpRight className="h-3 w-3" /></a>)}</div>
      <p className="mt-3 text-[11px] text-muted-foreground"><Database className="mr-1 inline h-3 w-3" />Model training runs locally and ships a read-only forecast artifact. This page never starts Databricks compute or calls an AI API.</p>
    </CardContent></Card>
    {data.warnings.filter(w => /unavailable|differ/.test(w)).map(warning => <p key={warning} role="alert" className="rounded-xl border border-amber-500/30 p-4 text-xs text-muted-foreground">{warning}</p>)}
  </div>;
}
