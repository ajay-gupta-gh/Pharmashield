import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { EChartsOption } from "echarts";
import { AlertCircle, Boxes, Pill, Warehouse } from "lucide-react";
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

export function InventoryPage() {
  const [medicine, setMedicine] = useState("");
  const [region, setRegion] = useState("");
  const [warehouse, setWarehouse] = useState("");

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
          title="Low Cover Positions"
          value={formatNumber(data.summary.low_cover_positions)}
          subtitle="Below 5 days cover or safety stock"
          icon={AlertCircle}
          accent="amber"
        />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Warehouse Stock Distribution</CardTitle>
            <CardDescription>Available and reserved inventory by warehouse</CardDescription>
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
          <CardDescription>Showing lowest cover positions first</CardDescription>
        </CardHeader>
        <CardContent>
          {data.records.length > 0 ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Medicine ID</TableHead>
                  <TableHead>Region</TableHead>
                  <TableHead>Warehouse</TableHead>
                  <TableHead>Supplier ID</TableHead>
                  <TableHead className="text-right">Available</TableHead>
                  <TableHead className="text-right">Safety Stock</TableHead>
                  <TableHead className="text-right">Days of Cover</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.records.slice(0, 100).map((r, i) => (
                  <TableRow key={`${r.medicine_id}-${r.warehouse_id}-${i}`}>
                    <TableCell className="font-mono font-medium">{r.medicine_id ?? "Unavailable"}</TableCell>
                    <TableCell>{r.region ?? "Unavailable"}</TableCell>
                    <TableCell className="font-mono text-xs">{r.warehouse_id ?? "Unavailable"}</TableCell>
                    <TableCell className="font-mono text-xs">{r.supplier_id ?? "—"}</TableCell>
                    <TableCell className="text-right font-semibold">{formatNumber(r.available_stock)}</TableCell>
                    <TableCell className="text-right text-muted-foreground">{formatNumber(r.safety_stock)}</TableCell>
                    <TableCell className="text-right">
                      {r.days_of_cover !== undefined ? (
                        <Badge variant={r.days_of_cover < 5 ? "critical" : r.days_of_cover < 10 ? "medium" : "low"}>
                          {r.days_of_cover.toFixed(1)}d
                        </Badge>
                      ) : (
                        "—"
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : (
            <EmptyState description="No inventory positions match your selected filters." />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
