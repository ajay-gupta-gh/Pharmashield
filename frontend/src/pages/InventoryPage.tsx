import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { EChartsOption } from "echarts";
import { AlertCircle, Boxes, Pill, Warehouse } from "lucide-react";
import { api } from "@/lib/api";
import { formatNumber } from "@/lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { EChartsPanel } from "@/components/charts/EChartsPanel";
import { KpiCard } from "@/components/shared/KpiCard";
import { ModeBanner } from "@/components/shared/ModeBanner";
import { FilterBar } from "@/components/shared/FilterBar";
import { EmptyState, ErrorState, PageLoadingSkeleton } from "@/components/shared/States";

export function InventoryPage() {
  const [medicine, setMedicine] = useState("");
  const [region, setRegion] = useState("");
  const [warehouse, setWarehouse] = useState("");
  const [inventoryView, setInventoryView] = useState<"stock" | "planning">("stock");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["inventory", medicine, region, warehouse],
    queryFn: () => api.inventory({ medicine, region, warehouse }),
  });

  const whOption = useMemo<EChartsOption>(() => {
    const rows = data?.by_warehouse ?? [];
    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      legend: { top: 0, right: 8, textStyle: { fontSize: 11 } },
      xAxis: { type: "category", data: rows.map((w) => w.warehouse_id) },
      yAxis: { type: "value", name: "Units", nameTextStyle: { fontSize: 10 } },
      series: [
        {
          name: "Available Stock",
          type: "bar",
          barMaxWidth: 34,
          itemStyle: { color: "#0D9488", borderRadius: [5, 5, 0, 0] },
          data: rows.map((w) => w.available_stock),
        },
        ...(rows.some((w) => w.reserved_stock !== null)
          ? [
              {
                name: "Reserved Stock",
                type: "bar" as const,
                barMaxWidth: 34,
                itemStyle: { color: "#0B1F3A", borderRadius: [5, 5, 0, 0] },
                data: rows.map((w) => w.reserved_stock ?? 0),
              },
            ]
          : []),
      ],
    };
  }, [data]);

  const regOption = useMemo<EChartsOption>(() => {
    const rows = data?.by_region ?? [];
    return {
      tooltip: { trigger: "item" },
      legend: { bottom: 0, textStyle: { fontSize: 11 } },
      series: [
        {
          name: "Regional Share",
          type: "pie",
          radius: ["46%", "74%"],
          center: ["50%", "44%"],
          label: { formatter: "{b}: {d}%", fontSize: 11 },
          data: rows.map((r, i) => ({
            name: r.region,
            value: r.available_stock,
            itemStyle: { color: ["#0B1F3A", "#0D9488", "#38BDF8"][i % 3] },
          })),
        },
      ],
    };
  }, [data]);

  if (isLoading) return <PageLoadingSkeleton />;
  if (error) return <ErrorState message={(error as Error).message} onRetry={() => refetch()} />;
  if (!data) return null;
  const hasSupplier = data.records.some((record) => record.supplier_id !== null);
  const hasSafetyStock = data.records.some((record) => record.safety_stock !== null);
  const hasDaysOfCover = data.records.some((record) => record.days_of_cover !== undefined);
  const hasReservedStock = data.summary.total_reserved_stock !== null;

  return (
    <div className="space-y-5 page-enter">
      <ModeBanner provenance={data.provenance} warnings={data.warnings} />

      <FilterBar
        medicine={medicine}
        region={region}
        warehouse={warehouse}
        showWarehouse
        onMedicineChange={setMedicine}
        onRegionChange={setRegion}
        onWarehouseChange={setWarehouse}
        onReset={() => {
          setMedicine("");
          setRegion("");
          setWarehouse("");
        }}
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          title="Available Stock"
          value={formatNumber(data.summary.total_available_stock)}
          subtitle="Total on-hand units"
          icon={Boxes}
          accent="teal"
        />
        <KpiCard
          title="Unique Medicines"
          value={formatNumber(data.summary.unique_medicines)}
          subtitle="Tracked SKU identifiers"
          icon={Pill}
          accent="navy"
        />
        <KpiCard
          title="Warehouses"
          value={formatNumber(data.summary.warehouses_count)}
          subtitle="Active storage nodes"
          icon={Warehouse}
          accent="slate"
        />
        <KpiCard
          title={data.summary.low_cover_positions !== null ? "Low Cover Positions" : "Inventory Positions"}
          value={formatNumber(data.summary.low_cover_positions ?? data.summary.inventory_positions ?? data.records.length)}
          subtitle={data.summary.low_cover_positions !== null ? "Below recorded cover or safety threshold" : "SKU and warehouse stock records"}
          icon={AlertCircle}
          accent="amber"
        />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Warehouse Stock Distribution</CardTitle>
            <CardDescription>{hasReservedStock ? "Available and reserved inventory by warehouse" : "Available inventory by warehouse"}</CardDescription>
          </CardHeader>
          <CardContent>
            {data.by_warehouse.length > 0 ? (
              <EChartsPanel option={whOption} height={280} />
            ) : (
              <EmptyState description="No warehouse stock records available." />
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Regional Inventory Share</CardTitle>
            <CardDescription>Proportion of available stock by region</CardDescription>
          </CardHeader>
          <CardContent>
            {data.by_region.length > 0 ? (
              <EChartsPanel option={regOption} height={280} />
            ) : (
              <EmptyState description="No regional inventory data available." />
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Warehouse-Level Inventory Positions</CardTitle>
          <CardDescription>Stock balances from the exported inventory snapshot</CardDescription>
          {data.planning?.kind ? (
            <div role="tablist" aria-label="Inventory view" className="flex flex-wrap gap-2 pt-2">
              <Button role="tab" aria-selected={inventoryView === "stock"} variant={inventoryView === "stock" ? "default" : "outline"} size="sm" onClick={() => setInventoryView("stock")}>Stock balances</Button>
              <Button role="tab" aria-selected={inventoryView === "planning"} variant={inventoryView === "planning" ? "default" : "outline"} size="sm" onClick={() => setInventoryView("planning")}>Prototype planning</Button>
            </div>
          ) : null}
        </CardHeader>
        <CardContent>
          {inventoryView === "stock" ? <>
          {data.records.length > 0 ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Medicine ID</TableHead>
                  <TableHead>Region</TableHead>
                  <TableHead>Warehouse</TableHead>
                  {hasSupplier ? <TableHead>Supplier ID</TableHead> : null}
                  <TableHead className="text-right">Available</TableHead>
                  {hasSafetyStock ? <TableHead className="text-right">Safety Stock</TableHead> : null}
                  {hasDaysOfCover ? <TableHead className="text-right">Days of Cover</TableHead> : null}
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.records.map((r, i) => (
                  <TableRow key={`${r.medicine_id}-${r.warehouse_id}-${i}`}>
                    <TableCell className="font-mono font-medium">{r.medicine_id ?? "Unavailable"}</TableCell>
                    <TableCell>{r.region ?? "Unavailable"}</TableCell>
                    <TableCell className="font-mono text-xs">{r.warehouse_id ?? "Unavailable"}</TableCell>
                    {hasSupplier ? <TableCell className="font-mono text-xs">{r.supplier_id ?? "—"}</TableCell> : null}
                    <TableCell className="text-right font-semibold">{formatNumber(r.available_stock)}</TableCell>
                    {hasSafetyStock ? <TableCell className="text-right text-muted-foreground">{formatNumber(r.safety_stock)}</TableCell> : null}
                    {hasDaysOfCover ? <TableCell className="text-right">
                      {r.days_of_cover !== undefined ? (
                        <Badge variant={r.days_of_cover < 5 ? "critical" : r.days_of_cover < 10 ? "medium" : "low"}>
                          {r.days_of_cover.toFixed(1)}d
                        </Badge>
                      ) : (
                        "—"
                      )}
                    </TableCell> : null}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <EmptyState description="No inventory positions match your selected filters." />
          )}
          {!hasSafetyStock || !hasDaysOfCover ? <p className="mt-3 text-xs text-muted-foreground">Recorded safety thresholds, reservations, and supplier assignments are absent from this export. The Prototype planning tab provides labelled estimates from the saved forecast and supplier records.</p> : null}
          </> : (
            <div className="space-y-4">
              <div className="space-y-2 rounded-lg border border-amber-500/30 bg-amber-50/60 p-3 text-xs text-amber-950 dark:bg-amber-950/30 dark:text-amber-100">
                <p className="font-semibold">Prototype estimates · Human review required</p>
                {data.planning?.assumptions?.map((assumption) => <p key={assumption}>{assumption}</p>)}
              </div>
              <div className="flex flex-wrap gap-2">
                <Badge variant="neutral">{data.planning?.positions_estimated ?? 0} estimated positions</Badge>
                <Badge variant="medium">{data.planning?.reorder_candidates ?? 0} replenishment reviews</Badge>
                <Badge variant="neutral">{data.planning?.low_buffer_positions ?? 0} below one-day buffer</Badge>
              </div>
              {(data.planning?.positions?.length ?? 0) > 0 ? (
                <Table>
                  <TableHeader><TableRow>
                    <TableHead>Medicine / Region</TableHead><TableHead>Warehouse</TableHead>
                    <TableHead className="text-right">Est. Demand / d</TableHead><TableHead className="text-right">Suggested Safety</TableHead>
                    <TableHead className="text-right">Est. Gross Cover</TableHead><TableHead className="text-right">Reorder Point</TableHead>
                    <TableHead>Supplier Candidate</TableHead><TableHead>Advisory</TableHead>
                  </TableRow></TableHeader>
                  <TableBody>{data.planning?.positions?.map((position) => <TableRow key={`${position.medicine_id}-${position.region}-${position.warehouse_id}`}>
                    <TableCell><p className="font-mono font-medium">{position.medicine_id}</p><p className="text-xs text-muted-foreground">{position.region}</p></TableCell>
                    <TableCell className="font-mono text-xs">{position.warehouse_id}</TableCell>
                    <TableCell className="text-right">{formatNumber(position.estimated_daily_demand, 1)}</TableCell>
                    <TableCell className="text-right">{formatNumber(position.suggested_safety_stock)}</TableCell>
                    <TableCell className="text-right">{position.estimated_gross_days_of_cover === null ? "No forecast demand" : `${position.estimated_gross_days_of_cover.toFixed(1)}d`}</TableCell>
                    <TableCell className="text-right">{position.suggested_reorder_point === null ? "—" : formatNumber(position.suggested_reorder_point)}</TableCell>
                    <TableCell><p className="font-mono text-xs">{position.candidate_supplier?.supplier_id ?? "Evidence pending"}</p>{position.candidate_supplier ? <p className="text-xs text-muted-foreground">{position.candidate_supplier.lead_time_days}d lead · {position.candidate_supplier.on_time_rate_pct.toFixed(0)}% on-time</p> : null}</TableCell>
                    <TableCell><Badge variant={position.reorder_suggested ? "medium" : "neutral"}>{position.status}</Badge></TableCell>
                  </TableRow>)}</TableBody>
                </Table>
              ) : <EmptyState description="Complete seven-day forecasts and matching warehouse positions are needed for planning estimates." />}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
