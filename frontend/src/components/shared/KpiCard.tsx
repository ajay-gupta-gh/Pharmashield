import type { LucideIcon } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

interface KpiCardProps {
  title: string;
  value: string;
  subtitle?: string;
  icon: LucideIcon;
  accent?: "navy" | "teal" | "amber" | "rose" | "slate";
  badgeText?: string;
  badgeVariant?: "default" | "neutral" | "teal" | "low" | "medium" | "high" | "critical";
}

const accentStyles = {
  navy: "bg-navy-50 text-navy-900 dark:bg-navy-700/60 dark:text-slate-100",
  teal: "bg-teal-50 text-teal-700 dark:bg-teal-900/40 dark:text-teal-300",
  amber: "bg-amber-50 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300",
  rose: "bg-rose-50 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300",
  slate: "bg-secondary text-muted-foreground",
};

export function KpiCard({
  title,
  value,
  subtitle,
  icon: Icon,
  accent = "teal",
  badgeText,
  badgeVariant = "neutral",
}: KpiCardProps) {
  return (
    <Card className="overflow-hidden">
      <CardContent className="p-5">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              {title}
            </p>
            <p className="mt-2 truncate text-2xl font-bold tracking-tight text-foreground">
              {value}
            </p>
          </div>
          <div className={cn("flex h-10 w-10 shrink-0 items-center justify-center rounded-lg", accentStyles[accent])}>
            <Icon className="h-5 w-5" />
          </div>
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          {subtitle ? <p className="text-xs text-muted-foreground">{subtitle}</p> : <span />}
          {badgeText ? <Badge variant={badgeVariant}>{badgeText}</Badge> : null}
        </div>
      </CardContent>
    </Card>
  );
}
