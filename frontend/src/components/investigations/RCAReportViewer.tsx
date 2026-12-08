"use client";

import { useState } from "react";
import { Download } from "lucide-react";
import ReactMarkdown from "react-markdown";
import { apiClient } from "@/lib/api/client";
import { formatUtcTimestamp } from "@/lib/utilities/url";
import type { RCAReport } from "@/lib/validation/schemas";
import { EmptyState } from "@/components/common/StateViews";

export function RCAReportViewer({
  investigationId,
  reports,
  onSelectEvidence,
}: {
  investigationId: string;
  reports: RCAReport[];
  onSelectEvidence?: (evidenceId: string) => void;
}) {
  const sorted = [...reports].sort((a, b) => b.version - a.version);
  const [selectedId, setSelectedId] = useState<string>(sorted[0]?.report_id ?? "");
  const [exporting, setExporting] = useState(false);

  if (sorted.length === 0) {
    return (
      <EmptyState
        title="No RCA report generated yet"
        description="The 12-section Root Cause Analysis report will appear once synthesis completes."
      />
    );
  }

  const activeReport = sorted.find((r) => r.report_id === selectedId) ?? sorted[0];

  const handleDownloadMarkdown = async () => {
    setExporting(true);
    try {
      const md = await apiClient.exportReportMarkdown(investigationId);
      const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${investigationId}-v${activeReport.version}.md`;
      a.click();
      URL.revokeObjectURL(url);
    } finally {
      setExporting(false);
    }
  };

  return (
    <section className="space-y-4" aria-label="RCA Report Viewer">
      <div className="flex flex-wrap items-center justify-between gap-3 p-3 rounded-lg border border-slate-800 bg-slate-900/60">
        <div className="flex items-center gap-3">
          <label className="text-xs text-slate-300 flex items-center gap-2">
            <span>Version</span>
            <select
              value={activeReport.report_id}
              onChange={(e) => setSelectedId(e.target.value)}
              className="rounded bg-slate-950 border border-slate-700 px-2.5 py-1 text-xs text-slate-100"
            >
              {sorted.map((r) => (
                <option key={r.report_id} value={r.report_id}>
                  v{r.version} ({r.report_id}) {r.superseded ? "[Superseded]" : "[Latest]"}
                </option>
              ))}
            </select>
          </label>
          {activeReport.superseded ? (
            <span className="px-2 py-0.5 rounded bg-slate-700 text-slate-200 text-xs">
              Superseded Historical Version
            </span>
          ) : null}
          {activeReport.inconclusive ? (
            <span className="px-2 py-0.5 rounded bg-yellow-500/20 text-yellow-300 border border-yellow-500/40 text-xs">
              Inconclusive Outcome
            </span>
          ) : null}
        </div>

        <button
          type="button"
          onClick={() => void handleDownloadMarkdown()}
          disabled={exporting}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-sky-500/15 hover:bg-sky-500/25 text-sky-300 border border-sky-500/30 text-xs font-medium disabled:opacity-50"
        >
          <Download className="h-3.5 w-3.5" aria-hidden="true" />
          {exporting ? "Exporting..." : "Export Markdown"}
        </button>
      </div>

      <div className="p-5 rounded-lg border border-slate-800 bg-slate-900/60 space-y-5 text-sm">
        <div className="flex flex-wrap justify-between gap-2 text-xs text-slate-400 border-b border-slate-800 pb-3">
          <span>
            Report <strong className="text-slate-200">v{activeReport.version}</strong> (
            <code>{activeReport.report_id}</code>)
          </span>
          <span>Review Status: {activeReport.review_status}</span>
          <span>Generated: {formatUtcTimestamp(activeReport.generated_at)}</span>
        </div>

        <div>
          <h3 className="text-xs uppercase tracking-wider text-slate-400 mb-1">1. Summary</h3>
          <div className="prose prose-invert prose-sm max-w-none text-slate-200">
            <ReactMarkdown>{activeReport.summary}</ReactMarkdown>
          </div>
        </div>

        <div>
          <h3 className="text-xs uppercase tracking-wider text-slate-400 mb-1">
            2. Affected Services
          </h3>
          <p className="text-slate-200">
            {activeReport.affected_services.length > 0
              ? activeReport.affected_services.join(", ")
              : "None specified"}
          </p>
        </div>

        <div>
          <h3 className="text-xs uppercase tracking-wider text-slate-400 mb-1">
            3. Incident Timeline
          </h3>
          {activeReport.incident_timeline.length === 0 ? (
            <p className="text-xs text-slate-500">No timeline events recorded.</p>
          ) : (
            <ul className="space-y-1.5 text-xs">
              {activeReport.incident_timeline.map((ev, idx) => (
                <li key={idx} className="text-slate-200">
                  <span className="text-slate-400 font-mono mr-2">
                    [{formatUtcTimestamp(ev.timestamp)}]
                  </span>
                  {ev.description}
                </li>
              ))}
            </ul>
          )}
        </div>

        <div>
          <h3 className="text-xs uppercase tracking-wider text-slate-400 mb-1">4. Observed Facts</h3>
          <ul className="list-disc list-inside text-slate-200 space-y-1 text-xs">
            {activeReport.observed_facts.map((fact, idx) => (
              <li key={idx}>{fact}</li>
            ))}
          </ul>
        </div>

        <div>
          <h3 className="text-xs uppercase tracking-wider text-slate-400 mb-1">
            5. Ranked Hypotheses
          </h3>
          <ul className="space-y-1.5 text-xs">
            {activeReport.ranked_hypotheses.map((h) => (
              <li key={h.hypothesis_id} className="text-slate-200">
                <strong className="font-mono text-sky-300">{h.hypothesis_id}</strong>:{" "}
                {h.statement}
              </li>
            ))}
          </ul>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <h3 className="text-xs uppercase tracking-wider text-slate-400 mb-1">
              6. Supporting Evidence
            </h3>
            <div className="flex flex-wrap gap-1.5">
              {activeReport.supporting_evidence_ids.map((id) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => onSelectEvidence?.(id)}
                  className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 text-xs font-mono"
                >
                  {id}
                </button>
              ))}
            </div>
          </div>
          <div>
            <h3 className="text-xs uppercase tracking-wider text-slate-400 mb-1">
              7. Contradicting Evidence
            </h3>
            <div className="flex flex-wrap gap-1.5">
              {activeReport.contradicting_evidence_ids.length === 0 ? (
                <span className="text-xs text-slate-500">None</span>
              ) : (
                activeReport.contradicting_evidence_ids.map((id) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => onSelectEvidence?.(id)}
                    className="px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-300 border border-rose-500/30 text-xs font-mono"
                  >
                    {id}
                  </button>
                ))
              )}
            </div>
          </div>
        </div>

        <div>
          <h3 className="text-xs uppercase tracking-wider text-slate-400 mb-1">
            8–9. Confidence, Uncertainty & Limitations
          </h3>
          <p className="text-xs text-slate-200">
            {activeReport.confidence_assessment || "Not specified."}
          </p>
          {activeReport.uncertainty_notes.length > 0 ? (
            <ul className="list-disc list-inside text-xs text-amber-200/90 mt-1">
              {activeReport.uncertainty_notes.map((n, idx) => (
                <li key={idx}>{n}</li>
              ))}
            </ul>
          ) : null}
        </div>

        <div>
          <h3 className="text-xs uppercase tracking-wider text-slate-400 mb-1">
            10. Recommended Next Steps
          </h3>
          <ul className="list-disc list-inside text-slate-200 space-y-1 text-xs">
            {activeReport.recommended_next_steps.map((step, idx) => (
              <li key={idx}>{step}</li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}
