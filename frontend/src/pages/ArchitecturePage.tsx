import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Clock, Database, FileCode2, Layers, Server, Workflow } from "lucide-react";
import { api } from "@/lib/api";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ModeBanner } from "@/components/shared/ModeBanner";
import { ErrorState, PageLoadingSkeleton } from "@/components/shared/States";

export function ArchitecturePage() {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["architecture"],
    queryFn: api.architecture,
  });

  if (isLoading) return <PageLoadingSkeleton />;
  if (error) return <ErrorState message={(error as Error).message} onRetry={() => refetch()} />;
  if (!data) return null;

  return (
    <div className="space-y-5 page-enter">
      <ModeBanner provenance={data.provenance} />

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle>Existing Azure Databricks Infrastructure</CardTitle>
              <CardDescription>{data.workspace.prototype_scale}</CardDescription>
            </div>
            <Badge variant="teal">Read-Only Integration</Badge>
          </div>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 text-xs">
            {[
              { label: "Workspace", value: data.workspace.name, icon: Server },
              { label: "Hostname", value: data.workspace.hostname, icon: Server },
              { label: "Unity Catalog", value: data.workspace.catalog, icon: Database },
              { label: "Lakeflow Job", value: data.workspace.lakeflow_job, icon: Workflow },
              { label: "MLflow Model", value: data.workspace.registered_model, icon: Layers },
              { label: "Baseline Algorithm", value: data.workspace.baseline_algorithm, icon: CheckCircle2 },
            ].map(({ label, value, icon: Icon }) => (
              <div key={label} className="rounded-lg border border-border/70 bg-muted/35 p-3">
                <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  <Icon className="h-3.5 w-3.5 text-teal-600" />
                  {label}
                </div>
                <p className="mt-1 break-all font-mono text-xs font-medium text-foreground">{value}</p>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>End-to-End Platform Data Flow</CardTitle>
          <CardDescription>Bronze → Quarantine / Silver → Gold → MLflow → FastAPI → React Control Center</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="flex flex-col gap-3 lg:flex-row lg:items-stretch lg:overflow-x-auto pb-2">
            {data.layers.map((layer, idx) => (
              <div key={layer.name} className="flex items-center gap-2 shrink-0 lg:w-52">
                <div className="flex h-full w-full flex-col rounded-xl border border-border bg-card p-3.5 shadow-sm">
                  <Badge variant={idx <= 3 ? "teal" : "neutral"} className="w-fit">
                    {idx + 1}. {layer.name}
                  </Badge>
                  <p className="mt-2 text-xs text-muted-foreground">{layer.purpose}</p>
                  <ul className="mt-2 space-y-1">
                    {layer.objects.slice(0, 4).map((obj) => (
                      <li key={obj} className="truncate font-mono text-[10px] text-foreground/85" title={obj}>
                        • {obj}
                      </li>
                    ))}
                    {layer.objects.length > 4 ? (
                      <li className="text-[10px] text-muted-foreground">+{layer.objects.length - 4} more Gold tables</li>
                    ) : null}
                  </ul>
                </div>
                {idx < data.layers.length - 1 ? (
                  <ArrowRight className="hidden h-4 w-4 shrink-0 text-teal-600 lg:block" />
                ) : null}
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Existing Databricks Notebooks (01–10)</CardTitle>
            <CardDescription>Preserved as implemented in WorkspaceAjay — not rebuilt by this web application</CardDescription>
          </CardHeader>
          <CardContent className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {data.notebooks.map((nb) => (
              <div key={nb.id} className="rounded-lg border border-border/70 bg-muted/30 p-3 space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-1.5 font-mono text-xs font-semibold text-foreground">
                    <FileCode2 className="h-3.5 w-3.5 text-teal-600" />
                    {nb.name}
                  </span>
                  <Badge variant="neutral">{nb.stage}</Badge>
                </div>
                <p className="text-[11px] text-muted-foreground leading-relaxed">{nb.description}</p>
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Implementation Roadmap</CardTitle>
            <CardDescription>Clear separation of implemented vs planned future phases</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {data.phases.map((p) => (
              <div key={p.phase} className="rounded-lg border border-border/70 bg-muted/30 p-3 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-foreground">{p.phase}</span>
                  <Badge variant={p.status === "complete" ? "low" : "neutral"}>
                    {p.status === "complete" ? (
                      <>
                        <CheckCircle2 className="h-3 w-3" /> Complete
                      </>
                    ) : (
                      <>
                        <Clock className="h-3 w-3" /> Future
                      </>
                    )}
                  </Badge>
                </div>
                <ul className="space-y-1 text-[11px] text-muted-foreground">
                  {p.items.map((item) => (
                    <li key={item}>• {item}</li>
                  ))}
                </ul>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
