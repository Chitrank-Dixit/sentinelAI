"use client";

import { useEffect, useState } from "react";
import { apiClient } from "@/lib/api/client";
import type { ObservabilityProviderView, ProviderConnectivityResult } from "@/lib/validation/schemas";
import { ErrorState, LoadingState } from "@/components/common/StateViews";

export default function IntegrationsSettingsPage() {
  const [providers, setProviders] = useState<ObservabilityProviderView[]>([]);
  const [urls, setUrls] = useState<Record<string, string>>({});
  const [enabledMap, setEnabledMap] = useState<Record<string, boolean>>({});
  const [tokens, setTokens] = useState<Record<string, string>>({});
  const [testResults, setTestResults] = useState<Record<string, ProviderConnectivityResult>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await apiClient.listObservabilityIntegrations();
      setProviders(list);
      const nextUrls: Record<string, string> = {};
      const nextEnabled: Record<string, boolean> = {};
      for (const p of list) {
        nextUrls[p.provider] = p.base_url;
        nextEnabled[p.provider] = p.enabled;
      }
      setUrls(nextUrls);
      setEnabledMap(nextEnabled);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load integrations");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleSave = async (provider: "loki" | "prometheus" | "tempo") => {
    setError(null);
    try {
      const newToken = tokens[provider]?.trim();
      const updated = await apiClient.updateObservabilityIntegration(provider, {
        enabled: Boolean(enabledMap[provider]),
        base_url: urls[provider] ?? "",
        ...(newToken ? { auth_token: newToken } : {}),
      });
      setProviders((prev) => prev.map((p) => (p.provider === provider ? updated : p)));
      setTokens((prev) => ({ ...prev, [provider]: "" }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save integration");
    }
  };

  const handleTest = async (provider: "loki" | "prometheus" | "tempo") => {
    setError(null);
    try {
      const res = await apiClient.testObservabilityIntegration(provider);
      setTestResults((prev) => ({ ...prev, [provider]: res }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Connectivity test failed");
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-100">Observability Integrations</h1>
        <p className="text-sm text-slate-400">
          Stored tokens are masked (`********`) and never returned to the browser.
        </p>
      </div>

      {loading ? <LoadingState label="Loading observability providers..." /> : null}
      {error ? <ErrorState message={error} onRetry={() => void load()} /> : null}

      <div className="space-y-4">
        {providers.map((p) => {
          const test = testResults[p.provider];
          return (
            <div
              key={p.provider}
              className="p-5 rounded-lg border border-slate-800 bg-slate-900/60 space-y-3"
            >
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold uppercase text-slate-100">{p.provider}</h2>
                <label className="flex items-center gap-2 text-xs text-slate-300">
                  <input
                    type="checkbox"
                    checked={Boolean(enabledMap[p.provider])}
                    onChange={(e) =>
                      setEnabledMap((prev) => ({ ...prev, [p.provider]: e.target.checked }))
                    }
                  />
                  <span>Enabled</span>
                </label>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <label className="block text-xs text-slate-300 space-y-1">
                  <span>Base URL</span>
                  <input
                    type="url"
                    value={urls[p.provider] ?? ""}
                    onChange={(e) =>
                      setUrls((prev) => ({ ...prev, [p.provider]: e.target.value }))
                    }
                    className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-sm text-slate-100"
                  />
                </label>

                <label className="block text-xs text-slate-300 space-y-1">
                  <span>
                    Auth Token{" "}
                    {p.has_auth_token ? "(Stored: ******** — leave blank to keep)" : "(Optional)"}
                  </span>
                  <input
                    type="password"
                    value={tokens[p.provider] ?? ""}
                    onChange={(e) =>
                      setTokens((prev) => ({ ...prev, [p.provider]: e.target.value }))
                    }
                    placeholder={p.has_auth_token ? "********" : "Enter token"}
                    className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-sm text-slate-100"
                  />
                </label>
              </div>

              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => void handleSave(p.provider)}
                  className="px-3 py-1.5 rounded bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white"
                >
                  Save
                </button>
                <button
                  type="button"
                  onClick={() => void handleTest(p.provider)}
                  className="px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700"
                >
                  Test Connection
                </button>
                {test ? (
                  <span
                    className={`text-xs ${test.healthy ? "text-emerald-300" : "text-rose-300"}`}
                  >
                    {test.healthy ? "Healthy" : "Unavailable"}: {test.message}
                  </span>
                ) : null}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
