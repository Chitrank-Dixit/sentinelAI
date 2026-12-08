"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Play } from "lucide-react";
import { apiClient } from "@/lib/api/client";
import { formatUtcTimestamp } from "@/lib/utilities/url";
import type { Incident, InvestigationState } from "@/lib/validation/schemas";
import { EmptyState, ErrorState, LoadingState } from "@/components/common/StateViews";
import { SeverityBadge, StatusBadge } from "@/components/common/StatusBadge";

const VALID_NEXT_STATUSES: Record<string, string[]> = {
  open: ["investigating", "resolved", "closed"],
  investigating: ["resolved", "open"],
  resolved: ["closed", "open"],
  closed: [],
};

export default function IncidentDetailPage() {
  const { incidentId } = useParams<{ incidentId: string }>();
  const router = useRouter();

  const [incident, setIncident] = useState<Incident | null>(null);
  const [investigations, setInvestigations] = useState<InvestigationState[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [inc, invs] = await Promise.all([
        apiClient.getIncident(incidentId),
        apiClient.listIncidentInvestigations(incidentId),
      ]);
      setIncident(inc);
      setInvestigations(invs);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load incident");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [incidentId]);

  const handleStartInvestigation = async () => {
    setStarting(true);
    setError(null);
    try {
      const accepted = await apiClient.startInvestigation(incidentId);
      router.push(`/investigations/${accepted.investigation_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start investigation");
      setStarting(false);
    }
  };

  const handleTransition = async (nextStatus: string) => {
    setError(null);
    try {
      const updated = await apiClient.updateIncident(incidentId, { status: nextStatus });
      setIncident(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update incident status");
    }
  };

  if (loading) return <LoadingState label="Loading incident..." />;
  if (error && !incident) return <ErrorState message={error} onRetry={() => void load()} />;
  if (!incident) return null;

  const allowedTransitions = VALID_NEXT_STATUSES[incident.status] ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <span className="font-mono text-xs text-slate-400">{incident.incident_id}</span>
            <SeverityBadge severity={incident.severity} />
            <StatusBadge status={incident.status} />
          </div>
          <h1 className="text-2xl font-bold text-slate-100">{incident.title}</h1>
          <p className="text-sm text-slate-300">{incident.description || "No description."}</p>
        </div>

        <button
          type="button"
          onClick={() => void handleStartInvestigation()}
          disabled={starting}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white disabled:opacity-50"
        >
          <Play className="h-3.5 w-3.5" aria-hidden="true" />
          {starting ? "Starting..." : "Start Investigation"}
        </button>
      </div>

      {error ? <ErrorState message={error} /> : null}

      <div className="p-4 rounded-lg border border-slate-800 bg-slate-900/60 flex flex-wrap gap-6 text-xs">
        <div>
          <span className="text-slate-400">Affected Services: </span>
          <span className="text-slate-200">
            {incident.affected_services.length > 0 ? incident.affected_services.join(", ") : "None"}
          </span>
        </div>
        <div>
          <span className="text-slate-400">Window: </span>
          <span className="text-slate-200">
            {formatUtcTimestamp(incident.time_window.start_time)} →{" "}
            {formatUtcTimestamp(incident.time_window.end_time)}
          </span>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <span className="text-slate-400">Transition status:</span>
          {allowedTransitions.map((next) => (
            <button
              key={next}
              type="button"
              onClick={() => void handleTransition(next)}
              className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 capitalize"
            >
              Mark {next}
            </button>
          ))}
        </div>
      </div>

      <section className="space-y-3">
        <h2 className="text-base font-semibold text-slate-200">
          Investigation History ({investigations.length})
        </h2>
        {investigations.length === 0 ? (
          <EmptyState
            title="No investigations yet"
            description="Start an AI investigation to collect evidence, compare hypotheses, and generate an RCA report."
          />
        ) : (
          <div className="space-y-2">
            {investigations.map((inv) => (
              <Link
                key={inv.investigation_id}
                href={`/investigations/${inv.investigation_id}`}
                className="flex flex-wrap items-center justify-between gap-3 p-4 rounded-lg border border-slate-800 bg-slate-900/60 hover:border-slate-700"
              >
                <div>
                  <span className="font-mono text-xs text-sky-300">{inv.investigation_id}</span>
                  <p className="text-xs text-slate-400 mt-1">
                    Step: {inv.current_step} · Iteration: {inv.iteration} · Evidence:{" "}
                    {inv.evidence.length} · Hypotheses: {inv.hypotheses.length}
                  </p>
                </div>
                <StatusBadge status={inv.status} />
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
