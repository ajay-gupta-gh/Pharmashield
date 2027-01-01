import { useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  ArrowLeftRight,
  Boxes,
  CalendarClock,
  CalendarX2,
  Database,
  LayoutDashboard,
  Layers,
  Menu,
  Moon,
  Shield,
  Sun,
  TrendingUp,
  Truck,
  X,
} from "lucide-react";
import { api } from "@/lib/api";
import { useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ChatAssistant } from "@/components/ChatAssistant";

const NAV_GROUPS = [
  {
    label: "Supply Chain Intelligence",
    items: [
      { to: "/", label: "Executive Overview", icon: LayoutDashboard },
      { to: "/forecasting", label: "Demand Forecasting", icon: TrendingUp },
      { to: "/disease-demand", label: "Disease-aware Demand", icon: Activity },
      { to: "/shortages", label: "Shortage Intelligence", icon: AlertTriangle },
      { to: "/inventory", label: "Inventory Management", icon: Boxes },
      { to: "/transfers", label: "Redistribution", icon: ArrowLeftRight },
      { to: "/expiry", label: "Expiry Intelligence", icon: CalendarX2 },
      { to: "/suppliers", label: "Supplier Intelligence", icon: Truck },
    ],
  },
  {
    label: "DataOps & MLOps",
    items: [
      { to: "/dataops", label: "DataOps Control Center", icon: Database },
      { to: "/mlops", label: "MLOps Control Center", icon: Activity },
      { to: "/architecture", label: "System Architecture", icon: Layers },
    ],
  },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const { theme, toggleTheme } = useTheme();
  const location = useLocation();

  const { data: health } = useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    refetchInterval: false,
    staleTime: 15_000,
  });

  const currentItem = NAV_GROUPS.flatMap((g) => g.items).find((item) => item.to === location.pathname);

  const sidebarContent = (
    <div className="flex h-full flex-col bg-navy-900 text-slate-100">
      <div className="flex h-16 items-center justify-between border-b border-white/10 px-5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-teal-600/95 shadow-sm">
            <Shield className="h-5 w-5 text-white" />
          </div>
          <div className="leading-tight">
            <p className="text-sm font-bold tracking-tight text-white">PharmaShield AI</p>
            <p className="text-[10px] font-medium uppercase tracking-widest text-teal-300">
              Control Center
            </p>
          </div>
        </div>
        <button
          onClick={() => setMobileOpen(false)}
          className="rounded-md p-1 text-slate-300 hover:bg-white/10 lg:hidden"
          aria-label="Close navigation menu"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-6">
        {NAV_GROUPS.map((group) => (
          <div key={group.label}>
            <p className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-widest text-slate-400">
              {group.label}
            </p>
            <div className="space-y-1">
              {group.items.map(({ to, label, icon: Icon }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={to === "/"}
                  onClick={() => setMobileOpen(false)}
                  className={({ isActive }) =>
                    cn(
                      "flex items-center gap-2.5 rounded-lg px-3 py-2 text-[13px] font-medium transition-all",
                      isActive
                        ? "bg-teal-600/90 text-white shadow-sm"
                        : "text-slate-300 hover:bg-white/10 hover:text-white"
                    )
                  }
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span className="truncate">{label}</span>
                </NavLink>
              ))}
            </div>
          </div>
        ))}
      </nav>

      <div className="border-t border-white/10 p-4 text-[11px] text-slate-300 space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-slate-400">Catalog</span>
          <span className="font-mono text-teal-300">{health?.catalog ?? "pharmashield"}</span>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-slate-400">Baseline model</span>
          <span className="font-mono text-slate-200">XGBoost v1</span>
        </div>
        <p className="pt-1 text-[10px] leading-relaxed text-slate-400">
          Read-only advisory platform. No automated procurement, transfers, or model mutations.
        </p>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-background pb-16">
      {/* Desktop sidebar */}
      <aside className="hidden lg:fixed lg:inset-y-0 lg:left-0 lg:block lg:w-64 lg:z-30">
        {sidebarContent}
      </aside>

      {/* Mobile drawer */}
      {mobileOpen ? (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-slate-950/60 backdrop-blur-xs" onClick={() => setMobileOpen(false)} />
          <aside className="relative z-10 w-64 max-w-[82vw]">{sidebarContent}</aside>
        </div>
      ) : null}

      {/* Main area */}
      <div className="flex flex-1 flex-col lg:pl-64 min-w-0">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-3 border-b border-border/80 bg-card/90 px-4 backdrop-blur-md sm:px-6">
          <div className="flex items-center gap-3 min-w-0">
            <Button
              variant="ghost"
              size="icon"
              className="lg:hidden"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
            >
              <Menu className="h-5 w-5" />
            </Button>
            <div className="min-w-0">
              <h1 className="truncate text-base font-semibold tracking-tight text-foreground sm:text-lg">
                {currentItem?.label ?? "PharmaShield AI"}
              </h1>
              <p className="hidden truncate text-[11px] text-muted-foreground sm:block">
                Risk-aware pharmaceutical supply chain intelligence &amp; MLOps platform
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {health ? (
              <Badge variant={health.is_live && health.databricks_connected ? "teal" : health.is_live ? "critical" : "medium"}>
                <span
                  className={cn(
                    "h-1.5 w-1.5 rounded-full",
                    health.is_live && health.databricks_connected
                      ? "bg-teal-500"
                      : health.is_live
                      ? "bg-rose-500"
                      : "bg-amber-500"
                  )}
                />
                {health.is_live
                  ? health.databricks_connected
                    ? "LIVE DATABRICKS"
                    : "DATABRICKS OFFLINE"
                  : health.mode === "snapshot"
                    ? health.snapshot_loaded ? "LOCAL SNAPSHOT" : "SNAPSHOT UNAVAILABLE"
                    : "OFFLINE DEMO"}
              </Badge>
            ) : null}

            {health?.reference_date ? (
              <Badge variant="neutral" className="hidden md:inline-flex">
                <CalendarClock className="h-3 w-3" />
                Ref: {health.reference_date}
              </Badge>
            ) : null}

            <Button
              variant="outline"
              size="icon"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === "light" ? "dark" : "light"} mode`}
              title={`Switch to ${theme === "light" ? "dark" : "light"} mode`}
            >
              {theme === "light" ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
            </Button>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 max-w-[1440px] w-full mx-auto space-y-5">
          {children}
        </main>
      </div>
      <ChatAssistant />
    </div>
  );
}
