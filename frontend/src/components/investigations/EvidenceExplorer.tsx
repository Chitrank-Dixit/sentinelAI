"use client";

import { useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { apiClient } from "@/lib/api/client";
import { formatUtcTimestamp } from "@/lib/utilities/url";
import type { EvidenceItem } from "@/lib/validation/schemas";
import { SafeExternalLink } from "@/components/common/SafeExternalLink";
import { EmptyState, ErrorState, LoadingState, PartialDataBanner } from "@/components/common/StateViews";

export function EvidenceExplorer({
  investigationId,
  providerErrors = [],
  highlightedEvidenceId,
}: {
  investigationId: string;
  providerErrors?: { provider: string; error_code: string; message: string }[];
  highlightedEvidenceId?: string | null;
}) {
  const [items, setItems] = useState<EvidenceItem[]>([]);
  const [sourceType, setSourceType] = useState("");
  const [provider, setProvider] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async (targetCursor: string | null) => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.listEvidence(investigationId, {
        source_type: sourceType || undefined,
        provider: provider || undefined,
        limit: 20,
        cursor: targetCursor,
      });
      setItems(res.items);
      setNextCursor(res.pagination.next_cursor);
      setHasMore(res.pagination.has_more);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evidence");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load(cursor);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [investigationId, sourceType, provider, cursor]);

  return (
    <section className="space-y-4" aria-label="Evidence Explorer">
      <PartialDataBanner items={providerErrors} />

      <div className="flex flex-wrap gap-3 items-center justify-between">
        <div className="flex flex-wrap gap-3">
          <label className="text-xs text-slate-300 flex items-center gap-2">
            <span>Source Type</span>
            <select
              value={sourceType}
              onChange={(e) => {
                setCursor(null);
                setSourceType(e.target.value);
              }}
              className="rounded bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-100"
            >
              <option value="">All</option>
              <option value="log">Log</option>
              <option value="metric">Metric</option>
              <option value="trace">Trace</option>
              <option value="deployment">Deployment</option>
            </select>
          </label>
          <label className="text-xs text-slate-300 flex items-center gap-2">
            <span>Provider</span>
            <select
              value={provider}
              onChange={(e) => {
                setCursor(null);
                setProvider(e.target.value);
              }}
              className="rounded bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-100"
            >
              <option value="">All</option>
              <option value="loki">Loki</option>
              <option value="prometheus">Prometheus</option>
              <option value="tempo">Tempo</option>
            </select>
          </label>
        </div>
        {hasMore && nextCursor ? (
          <button
            type="button"
            onClick={() => setCursor(nextCursor)}
            className="px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700"
          >
            Next Page
          </button>
        ) : null}
      </div>

      {loading ? <LoadingState label="Loading normalized evidence..." /> : null}
      {error ? <ErrorState message={error} onRetry={() => void load(cursor)} /> : null}

      {!loading && !error && items.length === 0 ? (
        <EmptyState
          title="No matching evidence items"
          description={
            providerErrors.length > 0
              ? "Some telemetry providers failed (see warning above). No evidence items matched the current filters."
              : "The observability providers returned no matching evidence for the selected filters."
          }
        />
      ) : null}

      <div className="space-y-3">
        {items.map((ev) => {
          const isHighlighted = highlightedEvidenceId === ev.evidence_id;
          return (
            <article
              key={ev.evidence_id}
              id={`ev-${ev.evidence_id}`}
              className={`p-4 rounded-lg border space-y-2.5 ${
                isHighlighted
                  ? "border-sky-400 bg-sky-950/20"
                  : "border-slate-800 bg-slate-900/60"
              }`}
            >
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="font-mono text-sky-300">{ev.evidence_id}</span>
                <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-200 uppercase">
                  {ev.source_type}
                </span>
                <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                  {ev.provenance.provider}
                </span>
                {ev.service ? (
                  <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                    {ev.service}
                  </span>
                ) : null}
                {ev.redacted ? (
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                    <ShieldCheck className="h-3 w-3" aria-hidden="true" />
                    Redacted
                  </span>
                ) : null}
                <span className="ml-auto text-slate-400">
                  {ev.timestamp_available
                    ? formatUtcTimestamp(ev.timestamp)
                    : "Observation timestamp unavailable"}
                </span>
              </div>

              <p className="text-sm font-medium text-slate-100">{ev.summary}</p>

              {ev.snippet ? (
                <pre className="p-3 rounded bg-slate-950 border border-slate-800 text-xs font-mono text-slate-300 overflow-x-auto whitespace-pre-wrap break-words">
                  <code>{ev.snippet}</code>
                </pre>
              ) : null}

              <div className="flex flex-wrap gap-x-6 gap-y-1 text-xs text-slate-400 pt-1 border-t border-slate-800/70">
                <span>
                  Query: <code className="text-slate-300">{ev.provenance.query}</code>
                </span>
                <span>Collected: {formatUtcTimestamp(ev.provenance.retrieved_at)}</span>
                <span>
                  Source: <SafeExternalLink href={ev.provenance.raw_ref} />
                </span>
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}
