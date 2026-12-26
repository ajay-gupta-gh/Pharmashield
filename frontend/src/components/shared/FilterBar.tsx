import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, Filter, RotateCcw } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface DropdownOption {
  value: string;
  label: string;
}

function FilterDropdown({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: DropdownOption[];
  onChange: (v: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const handleClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", handleClick);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleClick);
      document.removeEventListener("keydown", handleKey);
    };
  }, []);

  const active = options.find((o) => o.value === value) ?? options[0];

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-label={label}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className={cn(
          "inline-flex h-9 min-w-[148px] items-center justify-between gap-2 rounded-md border border-input bg-card px-3 text-xs font-medium text-foreground shadow-sm transition-colors hover:bg-secondary/50 focus:outline-none focus:ring-2 focus:ring-ring",
          value && "border-teal-600/50 bg-teal-50/40 dark:bg-teal-950/30"
        )}
      >
        <span className="truncate">{active?.label ?? label}</span>
        <ChevronDown className={cn("h-3.5 w-3.5 shrink-0 text-muted-foreground transition-transform", open && "rotate-180")} />
      </button>

      {open ? (
        <div
          role="listbox"
          aria-label={label}
          className="absolute left-0 top-full z-40 mt-1.5 max-h-64 min-w-[190px] overflow-y-auto rounded-lg border border-border bg-card p-1 shadow-lg"
        >
          {options.map((opt) => {
            const selected = opt.value === value;
            return (
              <button
                key={opt.value || "__all__"}
                type="button"
                role="option"
                aria-selected={selected}
                onClick={() => {
                  onChange(opt.value);
                  setOpen(false);
                }}
                className={cn(
                  "flex w-full items-center justify-between gap-2 rounded-md px-2.5 py-1.5 text-left text-xs transition-colors hover:bg-secondary",
                  selected && "bg-teal-50 font-semibold text-teal-800 dark:bg-teal-950/50 dark:text-teal-300"
                )}
              >
                <span className="truncate">{opt.label}</span>
                {selected ? <Check className="h-3.5 w-3.5 shrink-0 text-teal-600" /> : null}
              </button>
            );
          })}
        </div>
      ) : null}
    </div>
  );
}

interface FilterBarProps {
  medicine?: string;
  region?: string;
  warehouse?: string;
  dateFrom?: string;
  dateTo?: string;
  showMedicine?: boolean;
  showRegion?: boolean;
  showWarehouse?: boolean;
  showDates?: boolean;
  onMedicineChange?: (v: string) => void;
  onRegionChange?: (v: string) => void;
  onWarehouseChange?: (v: string) => void;
  onDateFromChange?: (v: string) => void;
  onDateToChange?: (v: string) => void;
  onReset?: () => void;
}

export function FilterBar({
  medicine = "",
  region = "",
  warehouse = "",
  dateFrom = "",
  dateTo = "",
  showMedicine = true,
  showRegion = true,
  showWarehouse = false,
  showDates = false,
  onMedicineChange,
  onRegionChange,
  onWarehouseChange,
  onDateFromChange,
  onDateToChange,
  onReset,
}: FilterBarProps) {
  const { data: filters } = useQuery({
    queryKey: ["filters"],
    queryFn: api.filters,
    staleTime: 60_000,
  });

  const medOptions: DropdownOption[] = [
    { value: "", label: "All Medicines (SKUs)" },
    ...(filters?.medicines ?? []).map((m) => ({ value: m, label: m })),
  ];
  const regOptions: DropdownOption[] = [
    { value: "", label: "All Regions" },
    ...(filters?.regions ?? []).map((r) => ({ value: r, label: r })),
  ];
  const whOptions: DropdownOption[] = [
    { value: "", label: "All Warehouses" },
    ...(filters?.warehouses ?? []).map((w) => ({ value: w, label: w })),
  ];

  return (
    <div className="flex flex-wrap items-center gap-2.5 rounded-xl border border-border/80 bg-card p-3 shadow-sm">
      <div className="flex items-center gap-1.5 pr-1 text-xs font-semibold text-muted-foreground">
        <Filter className="h-3.5 w-3.5 text-teal-600" />
        Filters
      </div>

      {showMedicine ? (
        <FilterDropdown
          label="Filter by medicine SKU"
          value={medicine}
          options={medOptions}
          onChange={(v) => onMedicineChange?.(v)}
        />
      ) : null}

      {showRegion ? (
        <FilterDropdown
          label="Filter by region"
          value={region}
          options={regOptions}
          onChange={(v) => onRegionChange?.(v)}
        />
      ) : null}

      {showWarehouse ? (
        <FilterDropdown
          label="Filter by warehouse"
          value={warehouse}
          options={whOptions}
          onChange={(v) => onWarehouseChange?.(v)}
        />
      ) : null}

      {showDates ? (
        <>
          <Input
            type="date"
            aria-label="Start date"
            value={dateFrom}
            min={filters?.date_range.min ?? undefined}
            max={filters?.date_range.max ?? undefined}
            onChange={(e) => onDateFromChange?.(e.target.value)}
          />
          <span className="text-xs text-muted-foreground">to</span>
          <Input
            type="date"
            aria-label="End date"
            value={dateTo}
            min={filters?.date_range.min ?? undefined}
            max={filters?.date_range.max ?? undefined}
            onChange={(e) => onDateToChange?.(e.target.value)}
          />
        </>
      ) : null}

      {onReset ? (
        <Button variant="ghost" size="sm" onClick={onReset} className="ml-auto text-muted-foreground">
          <RotateCcw className="h-3.5 w-3.5" />
          Reset
        </Button>
      ) : null}
    </div>
  );
}
