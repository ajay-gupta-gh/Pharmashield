import { AlertTriangle, CalendarClock, Database, ShieldCheck } from "lucide-react";
import type { DataProvenance } from "@/types/api";
import { Badge } from "@/components/ui/badge";

export function ModeBanner({ provenance, warnings }: { provenance?: DataProvenance; warnings?: string[] }) {
  if (!provenance) return null;

  return (
    <div className="space-y-2">
      {provenance.mode === "snapshot" ? (
        <div className="rounded-xl border border-blue-500/30 bg-blue-50 px-4 py-3 text-xs text-blue-950 dark:bg-blue-950/30 dark:text-blue-100">
          <p className="font-semibold">LOCAL DATABRICKS SNAPSHOT</p>
          <p className="mt-1">{provenance.notice}</p>
          {provenance.exported_at ? <p className="mt-1">Exported {new Date(provenance.exported_at).toLocaleString()}</p> : null}
          {provenance.reference_date ? <p>Historical simulation reference date {provenance.reference_date}</p> : null}
          <p>Synthetic prototype data · Advisory only</p>
        </div>
      ) : !provenance.is_live ? (
        <div className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-amber-500/35 bg-amber-50/90 px-4 py-3 text-amber-950 dark:border-amber-400/30 dark:bg-amber-950/40 dark:text-amber-100">
          <div className="flex items-start gap-2.5">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" />
            <div className="space-y-0.5 text-xs">
              <p className="font-semibold">
                OFFLINE DEMO MODE · Generated synthetic prototype data
              </p>
              <p className="text-amber-900/80 dark:text-amber-200/80">
                {provenance.notice}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {provenance.reference_date ? (
              <Badge variant="medium">
                <CalendarClock className="h-3 w-3" />
                Sim Ref Date: {provenance.reference_date}
              </Badge>
            ) : null}
            <Badge variant="neutral">
              <ShieldCheck className="h-3 w-3" />
              Advisory Only
            </Badge>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-teal-600/25 bg-teal-50/70 px-4 py-2.5 text-xs text-teal-950 dark:border-teal-500/30 dark:bg-teal-950/30 dark:text-teal-100">
          <div className="flex items-center gap-2">
            <Database className="h-4 w-4 text-teal-700 dark:text-teal-400" />
            <span className="font-medium">{provenance.source_label}</span>
            <span className="text-teal-800/80 dark:text-teal-200/75">• Synthetic prototype dataset • Read-only SQL</span>
          </div>
          <div className="flex items-center gap-2">
            {provenance.reference_date ? (
              <Badge variant="teal">Sim Ref Date: {provenance.reference_date}</Badge>
            ) : null}
            <Badge variant="neutral">Advisory Only</Badge>
          </div>
        </div>
      )}

      {warnings && warnings.length > 0 ? (
        <div className="rounded-lg border border-rose-500/30 bg-rose-50 px-3.5 py-2 text-xs text-rose-900 dark:bg-rose-950/35 dark:text-rose-200">
          <span className="font-semibold">Data warnings: </span>
          {warnings.join(" | ")}
        </div>
      ) : null}
    </div>
  );
}
