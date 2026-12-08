"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { RotateCcw, Square, Wifi, WifiOff } from "lucide-react";
import { apiClient } from "@/lib/api/client";
import { subscribeInvestigationEvents } from "@/lib/events/sse";
import { formatUtcTimestamp } from "@/lib/utilities/url";
import type { InvestigationState, RCAReport, SSEEventEnvelope } from "@/lib/validation/schemas";
import { ErrorState, LoadingState, PartialDataBanner } from "@/components/common/StateViews";
import { StatusBadge } from "@/components/common/StatusBadge";
import { EvidenceExplorer } from "@/components/investigations/EvidenceExplorer";
import { HypothesisComparison } from "@/components/investigations/HypothesisComparison";
import { RCAReportViewer } from "@/components/investigations/RCAReportViewer";
import { ReviewFeedbackPanel } from "@/components/investigations/ReviewFeedbackPanel";

type TabKey = "timeline" | "evidence" | "hypotheses" | "report" | "review";

export default function InvestigationWorkspacePage() {
  const { investigationId } = useParams<{ investigationId: string }>();

  const [investigation, setInvestigation] = useState<InvestigationState | null>(null);
  const [reports, setReports] = useState<RCAReport[]>([]);
  const [events, setEvents] = useState<SSEEventEnvelope[]>([]);
  const [sseStatus, setSseStatus] = useState<"connecting" | "connected" | "reconnecting" | "unavailable">(
    "connecting"
  );
  const [activeTab, setActiveTab] = useState<TabKey>("timeline");
  const [highlightedEvidenceId, setHighlightedEvidenceId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState(false);

  const loadAuthoritative = useCallback(async () => {
    try {
      const [inv, reps] = await Promise.all([
        apiClient.getInvestigation(investigationId),
        apiClient.listReports(investigationId).catch(() => [] as RCAReport[]),
      ]);
      setInvestigation(inv);
      setReports(reps);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load investigation");
    } finally {
      setLoading(false);
    }
  }, [investigationId]);

  useEffect(() => {
    void loadAuthoritative();
    const unsubscribe = subscribeInvestigationEvents({
      investigationId,
      onStatusChange: setSseStatus,
      onEvent: (ev) => {
        setEvents((prev) => {
          if (prev.some((p) => p.sequence_id === ev.sequence_id)) return prev;
          return [...prev, ev].slice(-200);
        });
        if (
          [
            "report_generated",
            "review_requested",
            "investigation_completed",
            "investigation_failed",
            "investigation_cancelled",
            "hypothesis_generated",
            "evidence_collected",
          ].includes(ev.type)
        ) {
          void loadAuthoritative();
        }
      },
      onResyncRequired: async () => {
        await loadAuthoritative();
      },
    });
    return () => {
      unsubscribe();
    };
  }, [investigationId, loadAuthoritative]);

  const handleCancel = async () => {
    setActionBusy(true);
    try {
      const updated = await apiClient.cancelInvestigation(investigationId);
      setInvestigation(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to cancel investigation");
    } finally {
      setActionBusy(false);
    }
  };

  const handleResume = async () => {
    setActionBusy(true);
    try {
      const updated = await apiClient.resumeInvestigation(investigationId);
      setInvestigation(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resume investigation");
    } finally {
      setActionBusy(false);
    }
  };

  const handleJumpToEvidence = (evidenceId: string) => {
    setHighlightedEvidenceId(evidenceId);
    setActiveTab("evidence");
  };

  if (loading) return <LoadingState label="Loading investigation workspace..." />;
  if (error && !investigation) {
    return <ErrorState message={error} onRetry={() => void loadAuthoritative()} />;
  }
  if (!investigation) return null;

  const canCancel = ["pending", "queued", "running", "paused"].includes(investigation.status);
  const canResume = ["paused", "failed", "cancelled"].includes(investigation.status);
  const allReports =
    reports.length > 0
      ? reports
      : investigation.report
        ? [investigation.report]
        : investigation.report_versions;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Link
              href={`/incidents/${investigation.incident.incident_id}`}
              className="text-sky-400 hover:underline font-mono"
            >
              {investigation.incident.incident_id}
            </Link>
            <span className="text-slate-600">/</span>
            <span className="font-mono text-slate-300">{investigation.investigation_id}</span>
            <StatusBadge status={investigation.status} />
            <span
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300"
              title="Live SSE connection status"
            >
              {sseStatus === "connected" ? (
                <Wifi className="h-3 w-3 text-emerald-400" aria-hidden="true" />
              ) : (
                <WifiOff className="h-3 w-3 text-amber-400" aria-hidden="true" />
              )}
              <span>SSE: {sseStatus}</span>
            </span>
          </div>
          <h1 className="text-xl font-bold text-slate-100">{investigation.incident.title}</h1>
          <p className="text-xs text-slate-400">
            Stage: <strong className="text-slate-200">{investigation.current_step}</strong> ·
            Iteration: {investigation.iteration} · Evidence: {investigation.evidence.length} ·
            Hypotheses: {investigation.hypotheses.length} · Updated:{" "}
            {formatUtcTimestamp(investigation.updated_at)}
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {canCancel ? (
            <button
              type="button"
              onClick={() => void handleCancel()}
              disabled={actionBusy}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-rose-600/80 hover:bg-rose-500 text-xs font-semibold text-white disabled:opacity-50"
            >
              <Square className="h-3.5 w-3.5" aria-hidden="true" />
              Cancel
            </button>
          ) : null}
          {canResume ? (
            <button
              type="button"
              onClick={() => void handleResume()}
              disabled={actionBusy}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              Resume
            </button>
          ) : null}
        </div>
      </div>

      {error ? <ErrorState message={error} onRetry={() => void loadAuthoritative()} /> : null}
      <PartialDataBanner items={investigation.provider_errors} />

      <div className="flex flex-wrap gap-1 border-b border-slate-800" role="tablist">
        {(
          [
            ["timeline", `Timeline (${events.length})`],
            ["evidence", `Evidence (${investigation.evidence.length})`],
            ["hypotheses", `Hypotheses (${investigation.hypotheses.length})`],
            ["report", `RCA Report (${allReports.length})`],
            ["review", "Review & Feedback"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={activeTab === key}
            onClick={() => setActiveTab(key)}
            className={`px-4 py-2 text-xs font-medium border-b-2 transition-colors ${
              activeTab === key
                ? "border-sky-400 text-sky-300"
                : "border-transparent text-slate-400 hover:text-slate-200"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {activeTab === "timeline" ? (
        <section className="space-y-2" aria-label="Investigation Timeline">
          {events.length === 0 ? (
            <p className="text-xs text-slate-400 p-4 rounded border border-slate-800 bg-slate-900/40">
              No live progress events buffered yet. Authoritative state is loaded via REST.
            </p>
          ) : (
            <ol className="space-y-2">
              {events.map((ev) => (
                <li
                  key={ev.sequence_id}
                  className="p-3 rounded-lg border border-slate-800 bg-slate-900/60 flex flex-wrap items-center justify-between gap-2 text-xs"
                >
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-slate-500">#{ev.sequence_id}</span>
                    <span className="px-2 py-0.5 rounded bg-slate-800 text-sky-300 font-mono">
                      {ev.type}
                    </span>
                    <span className="text-slate-200">
                      {typeof ev.data.message === "string" && ev.data.message
                        ? ev.data.message
                        : String(ev.data.step ?? "")}
                    </span>
                  </div>
                  <span className="text-slate-500">{formatUtcTimestamp(ev.timestamp)}</span>
                </li>
              ))}
            </ol>
          )}
        </section>
      ) : null}

      {activeTab === "evidence" ? (
        <EvidenceExplorer
          investigationId={investigationId}
          providerErrors={investigation.provider_errors}
          highlightedEvidenceId={highlightedEvidenceId}
        />
      ) : null}

      {activeTab === "hypotheses" ? (
        <HypothesisComparison
          hypotheses={investigation.hypotheses}
          onSelectEvidence={handleJumpToEvidence}
        />
      ) : null}

      {activeTab === "report" ? (
        <RCAReportViewer
          investigationId={investigationId}
          reports={allReports}
          onSelectEvidence={handleJumpToEvidence}
        />
      ) : null}

      {activeTab === "review" ? (
        <ReviewFeedbackPanel
          investigation={investigation}
          onUpdated={(next) => {
            setInvestigation(next);
            void loadAuthoritative();
          }}
        />
      ) : null}
    </div>
  );
}
