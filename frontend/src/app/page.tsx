"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Plus, Settings } from "lucide-react";
import { apiClient } from "@/lib/api/client";
import { formatUtcTimestamp } from "@/lib/utilities/url";
import type { Incident, InvestigationState, ObservabilityProviderView } from "@/lib/validation/schemas";
import { EmptyState, ErrorState, LoadingState } from "@/components/common/StateViews";
import { SeverityBadge, StatusBadge } from "@/components/common/StatusBadge";

export default function DashboardPage() {
  const [metrics, setMetrics] = useState<Record<string, number> | null>(null);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [investigations, setInvestigations] = useState<InvestigationState[]>([]);
  const [providers, setProviders] = useState<ObservabilityProviderView[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [m, inc, inv, prov] = await Promise.all([
        apiClient.getMetrics(),
        apiClient.listIncidents({ limit: 5 }),
        apiClient.listInvestigations({ limit: 5 }),
        apiClient.listObservabilityIntegrations(),
      ]);
      setMetrics(m);
      setIncidents(inc.items);
      setInvestigations(inv.items);
      setProviders(prov);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const activeCount = investigations.filter((i) =>
    ["pending", "queued", "running", "waiting_for_review", "paused"].includes(i.status)
  ).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-100">Operations Dashboard</h1>
          <p className="text-sm text-slate-400">
            Backend-derived incident workload, active investigations, and telemetry integration
            status.
          </p>
        </div>
        <div className="flex gap-2">
          <Link
            href="/settings/integrations"
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded bg-slate-800 hover:bg-slate-700 text-xs font-medium text-slate-200 border border-slate-700"
          >
            <Settings className="h-3.5 w-3.5" aria-hidden="true" />
            Integrations
          </Link>
          <Link
            href="/incidents/new"
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white"
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            New Incident
          </Link>
        </div>
      </div>

      {loading ? <LoadingState label="Loading dashboard metrics..." /> : null}
      {error ? <ErrorState message={error} onRetry={() => void load()} /> : null}

      {!loading && !error ? (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="p-4 rounded-lg border border-slate-800 bg-slate-900/60">
              <p className="text-xs text-slate-400">Total Incidents</p>
              <p className="text-2xl font-bold text-slate-100 mt-1">
                {metrics?.incidents_total ?? 0}
              </p>
            </div>
            <div className="p-4 rounded-lg border border-slate-800 bg-slate-900/60">
              <p className="text-xs text-slate-400">Total Investigations</p>
              <p className="text-2xl font-bold text-slate-100 mt-1">
                {metrics?.investigations_total ?? 0}
              </p>
            </div>
            <div className="p-4 rounded-lg border border-slate-800 bg-slate-900/60">
              <p className="text-xs text-slate-400">Active Investigations (Recent)</p>
              <p className="text-2xl font-bold text-sky-400 mt-1">{activeCount}</p>
            </div>
            <div className="p-4 rounded-lg border border-slate-800 bg-slate-900/60">
              <p className="text-xs text-slate-400">Evaluation Runs</p>
              <p className="text-2xl font-bold text-slate-100 mt-1">
                {metrics?.evaluations_total ?? 0}
              </p>
            </div>
          </div>

          <section className="space-y-2">
            <h2 className="text-sm font-semibold text-slate-200">Observability Providers</h2>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {providers.map((p) => (
                <div
                  key={p.provider}
                  className="p-3 rounded-lg border border-slate-800 bg-slate-900/60 flex items-center justify-between text-xs"
                >
                  <div>
                    <p className="font-semibold uppercase text-slate-200">{p.provider}</p>
                    <p className="text-slate-400 truncate max-w-[180px]">{p.base_url}</p>
                  </div>
                  <StatusBadge status={p.enabled ? "completed" : "paused"} />
                </div>
              ))}
            </div>
          </section>

          {incidents.length === 0 && investigations.length === 0 ? (
            <EmptyState
              title="Welcome to SentinelAI"
              description="No incidents have been recorded yet. Create your first incident or configure Grafana LGTM & LLM settings to begin."
              action={
                <Link
                  href="/incidents/new"
                  className="inline-block px-4 py-2 rounded bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white"
                >
                  Create First Incident
                </Link>
              }
            />
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <section className="space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-sm font-semibold text-slate-200">Recent Incidents</h2>
                  <Link href="/incidents" className="text-xs text-sky-400 hover:underline">
                    View all
                  </Link>
                </div>
                <div className="space-y-2">
                  {incidents.map((inc) => (
                    <Link
                      key={inc.incident_id}
                      href={`/incidents/${inc.incident_id}`}
                      className="block p-3 rounded-lg border border-slate-800 bg-slate-900/60 hover:border-slate-700"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-medium text-slate-100 truncate">
                          {inc.title}
                        </span>
                        <SeverityBadge severity={inc.severity} />
                      </div>
                      <div className="flex items-center justify-between mt-2 text-xs text-slate-400">
                        <StatusBadge status={inc.status} />
                        <span>{formatUtcTimestamp(inc.created_at)}</span>
                      </div>
                    </Link>
                  ))}
                </div>
              </section>

              <section className="space-y-3">
                <h2 className="text-sm font-semibold text-slate-200">Recent Investigations</h2>
                <div className="space-y-2">
                  {investigations.map((inv) => (
                    <Link
                      key={inv.investigation_id}
                      href={`/investigations/${inv.investigation_id}`}
                      className="block p-3 rounded-lg border border-slate-800 bg-slate-900/60 hover:border-slate-700"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-xs text-sky-300">
                          {inv.investigation_id}
                        </span>
                        <StatusBadge status={inv.status} />
                      </div>
                      <p className="text-xs text-slate-300 mt-1 truncate">{inv.incident.title}</p>
                      <p className="text-xs text-slate-500 mt-1">
                        Step: {inv.current_step} · Iteration: {inv.iteration}
                      </p>
                    </Link>
                  ))}
                </div>
              </section>
            </div>
          )}
        </>
      ) : null}
    </div>
  );
}
