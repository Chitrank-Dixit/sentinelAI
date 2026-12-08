"use client";

import { useEffect, useState } from "react";
import { Play } from "lucide-react";
import { apiClient } from "@/lib/api/client";
import { formatUtcTimestamp } from "@/lib/utilities/url";
import type { EvaluationResult, SyntheticScenario } from "@/lib/validation/schemas";
import { EmptyState, ErrorState, LoadingState } from "@/components/common/StateViews";
import { StatusBadge } from "@/components/common/StatusBadge";

export default function EvaluationsPage() {
  const [scenarios, setScenarios] = useState<SyntheticScenario[]>([]);
  const [runs, setRuns] = useState<EvaluationResult[]>([]);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [sc, rn] = await Promise.all([
        apiClient.listEvaluationScenarios(),
        apiClient.listEvaluationRuns(),
      ]);
      setScenarios(sc);
      setRuns(rn);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evaluations");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleRun = async (scenarioId?: string) => {
    setRunning(true);
    setError(null);
    try {
      await apiClient.runEvaluations(scenarioId);
      setRuns(await apiClient.listEvaluationRuns());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run evaluation");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-100">Synthetic Evaluations</h1>
          <p className="text-sm text-slate-400">
            Run built-in synthetic incident benchmarks and inspect citation accuracy and latency
            metrics (UC-017).
          </p>
        </div>
        <button
          type="button"
          onClick={() => void handleRun()}
          disabled={running}
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white disabled:opacity-50"
        >
          <Play className="h-3.5 w-3.5" aria-hidden="true" />
          {running ? "Running..." : "Run All Scenarios"}
        </button>
      </div>

      {loading ? <LoadingState label="Loading evaluation scenarios..." /> : null}
      {error ? <ErrorState message={error} onRetry={() => void load()} /> : null}

      {!loading && !error ? (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <section className="space-y-3">
            <h2 className="text-sm font-semibold text-slate-200">
              Scenarios ({scenarios.length})
            </h2>
            <div className="space-y-2">
              {scenarios.map((sc) => (
                <div
                  key={sc.scenario_id}
                  className="p-4 rounded-lg border border-slate-800 bg-slate-900/60 flex items-start justify-between gap-3"
                >
                  <div className="space-y-1">
                    <span className="font-mono text-xs text-sky-300">{sc.scenario_id}</span>
                    <h3 className="text-sm font-medium text-slate-100">{sc.title}</h3>
                    <p className="text-xs text-slate-400">{sc.description}</p>
                  </div>
                  <button
                    type="button"
                    disabled={running}
                    onClick={() => void handleRun(sc.scenario_id)}
                    className="shrink-0 px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700 disabled:opacity-50"
                  >
                    Run
                  </button>
                </div>
              ))}
            </div>
          </section>

          <section className="space-y-3">
            <h2 className="text-sm font-semibold text-slate-200">
              Evaluation Results ({runs.length})
            </h2>
            {runs.length === 0 ? (
              <EmptyState
                title="No evaluation runs yet"
                description="Trigger a scenario run to measure investigation accuracy and token usage."
              />
            ) : (
              <div className="space-y-2">
                {runs.map((run, idx) => (
                  <div
                    key={`${run.investigation_id}-${idx}`}
                    className="p-4 rounded-lg border border-slate-800 bg-slate-900/60 space-y-2 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-sky-300">{run.scenario_id}</span>
                      <StatusBadge status={run.passed ? "completed" : "failed"} />
                    </div>
                    <p className="text-slate-400">
                      Evaluated: {formatUtcTimestamp(run.evaluated_at)}
                    </p>
                    {run.metrics ? (
                      <p className="text-slate-300">
                        Citation Accuracy:{" "}
                        {typeof run.metrics.citation_accuracy === "number"
                          ? `${(run.metrics.citation_accuracy * 100).toFixed(0)}%`
                          : "N/A"}{" "}
                        · Tokens: {run.metrics.total_tokens ?? 0}
                      </p>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      ) : null}
    </div>
  );
}
