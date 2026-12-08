"use client";

import type { Hypothesis } from "@/lib/validation/schemas";
import { EmptyState } from "@/components/common/StateViews";

export function HypothesisComparison({
  hypotheses,
  onSelectEvidence,
}: {
  hypotheses: Hypothesis[];
  onSelectEvidence?: (evidenceId: string) => void;
}) {
  if (hypotheses.length === 0) {
    return (
      <EmptyState
        title="No hypotheses generated yet"
        description="Hypotheses will appear here once the AI Engine finishes correlating collected evidence."
      />
    );
  }

  return (
    <section className="space-y-4" aria-label="Hypothesis Comparison">
      <div className="p-3 rounded-md border border-slate-800 bg-slate-900/50 text-xs text-slate-300">
        Confidence values reflect model-estimated heuristic support based on collected evidence, not
        calibrated probabilities. Missing evidence is surfaced explicitly and is never treated as
        negative proof.
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {hypotheses.map((h) => (
          <article
            key={h.hypothesis_id}
            className="p-4 rounded-lg border border-slate-800 bg-slate-900/60 space-y-3"
          >
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="font-mono text-sky-300">{h.hypothesis_id}</span>
              <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-200 uppercase">
                {h.claim_type}
              </span>
              <span className="ml-auto font-semibold text-slate-200">
                Heuristic Support: {(h.confidence * 100).toFixed(0)}%
              </span>
            </div>

            <h3 className="text-sm font-semibold text-slate-100">{h.statement}</h3>
            <p className="text-xs text-slate-300 leading-relaxed">{h.rationale}</p>
            <p className="text-xs text-slate-400">
              <strong>Confidence rationale:</strong> {h.confidence_rationale}
            </p>

            <div className="space-y-1.5 pt-2 border-t border-slate-800/80 text-xs">
              <div>
                <span className="text-emerald-300 font-medium">Supporting Evidence: </span>
                {h.supporting_evidence_ids.length === 0 ? (
                  <span className="text-slate-500">None cited</span>
                ) : (
                  <span className="inline-flex flex-wrap gap-1.5">
                    {h.supporting_evidence_ids.map((id) => (
                      <button
                        key={id}
                        type="button"
                        onClick={() => onSelectEvidence?.(id)}
                        className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 font-mono hover:bg-emerald-500/25"
                      >
                        {id}
                      </button>
                    ))}
                  </span>
                )}
              </div>

              <div>
                <span className="text-rose-300 font-medium">Contradicting Evidence: </span>
                {h.contradicting_evidence_ids.length === 0 ? (
                  <span className="text-slate-500">None</span>
                ) : (
                  <span className="inline-flex flex-wrap gap-1.5">
                    {h.contradicting_evidence_ids.map((id) => (
                      <button
                        key={id}
                        type="button"
                        onClick={() => onSelectEvidence?.(id)}
                        className="px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-300 border border-rose-500/30 font-mono hover:bg-rose-500/25"
                      >
                        {id}
                      </button>
                    ))}
                  </span>
                )}
              </div>

              {h.missing_evidence.length > 0 ? (
                <div>
                  <span className="text-amber-300 font-medium">Missing Evidence (Unknowns): </span>
                  <ul className="list-disc list-inside text-amber-200/90 mt-1">
                    {h.missing_evidence.map((gap, idx) => (
                      <li key={idx}>{gap}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          </article>
        ))}
      </div>
    </section>
  );
}
