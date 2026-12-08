"use client";

import { useEffect, useState } from "react";
import { apiClient } from "@/lib/api/client";
import type { ModelProviderView, ProviderConnectivityResult } from "@/lib/validation/schemas";
import { ErrorState, LoadingState } from "@/components/common/StateViews";

export default function ModelSettingsPage() {
  const [modelView, setModelView] = useState<ModelProviderView | null>(null);
  const [provider, setProvider] = useState<"mock" | "openai_compatible" | "ollama" | "anthropic">(
    "mock"
  );
  const [modelName, setModelName] = useState("mock-sre-v1");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [testResult, setTestResult] = useState<ProviderConnectivityResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      setLoading(true);
      try {
        const view = await apiClient.getModelIntegration();
        setModelView(view);
        setProvider(view.provider);
        setModelName(view.model_name);
        setBaseUrl(view.base_url ?? "");
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load model settings");
      } finally {
        setLoading(false);
      }
    };
    void load();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const updated = await apiClient.updateModelIntegration({
        provider,
        model_name: modelName.trim(),
        base_url: baseUrl.trim() || null,
        ...(apiKey.trim() ? { api_key: apiKey.trim() } : {}),
        temperature: modelView?.temperature ?? 0,
        max_tokens: modelView?.max_tokens ?? 2048,
      });
      setModelView(updated);
      setApiKey("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save model configuration");
    }
  };

  const handleTest = async () => {
    setError(null);
    try {
      setTestResult(await apiClient.testModelIntegration());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Model connectivity test failed");
    }
  };

  if (loading) return <LoadingState label="Loading model configuration..." />;

  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-100">AI Model Provider</h1>
        <p className="text-sm text-slate-400">
          API keys are masked (`********`) and never returned to the browser.
        </p>
      </div>

      {error ? <ErrorState message={error} /> : null}

      <form
        onSubmit={(e) => void handleSave(e)}
        className="p-6 rounded-lg border border-slate-800 bg-slate-900/60 space-y-4"
      >
        <label className="block text-xs text-slate-300 space-y-1">
          <span>Provider</span>
          <select
            value={provider}
            onChange={(e) => setProvider(e.target.value as typeof provider)}
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
          >
            <option value="mock">Deterministic Mock (Local Dev)</option>
            <option value="ollama">Ollama</option>
            <option value="openai_compatible">OpenAI-Compatible (LM Studio / vLLM)</option>
            <option value="anthropic">Anthropic</option>
          </select>
        </label>

        <label className="block text-xs text-slate-300 space-y-1">
          <span>Model Name</span>
          <input
            type="text"
            required
            value={modelName}
            onChange={(e) => setModelName(e.target.value)}
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
          />
        </label>

        <label className="block text-xs text-slate-300 space-y-1">
          <span>Base URL (optional)</span>
          <input
            type="url"
            value={baseUrl}
            onChange={(e) => setBaseUrl(e.target.value)}
            placeholder="http://host.containers.internal:11434"
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
          />
        </label>

        <label className="block text-xs text-slate-300 space-y-1">
          <span>
            API Key {modelView?.has_api_key ? "(Stored: ******** — leave blank to keep)" : ""}
          </span>
          <input
            type="password"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            placeholder={modelView?.has_api_key ? "********" : "Enter API key"}
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
          />
        </label>

        <div className="flex items-center gap-3 pt-2">
          <button
            type="submit"
            className="px-4 py-2 rounded bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white"
          >
            Save Configuration
          </button>
          <button
            type="button"
            onClick={() => void handleTest()}
            className="px-4 py-2 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700"
          >
            Test Connectivity
          </button>
          {testResult ? (
            <span
              className={`text-xs ${testResult.healthy ? "text-emerald-300" : "text-rose-300"}`}
            >
              {testResult.healthy ? "Healthy" : "Unavailable"}: {testResult.message}
            </span>
          ) : null}
        </div>
      </form>
    </div>
  );
}
