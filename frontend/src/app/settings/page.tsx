import Link from "next/link";
import { Cpu, Plug } from "lucide-react";

export default function SettingsPage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-100">Settings</h1>
        <p className="text-sm text-slate-400">
          Configure Grafana LGTM observability endpoints and AI model providers. Secrets are
          masked on read and never stored in browser storage.
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Link
          href="/settings/integrations"
          className="p-5 rounded-lg border border-slate-800 bg-slate-900/60 hover:border-slate-700 space-y-2"
        >
          <div className="flex items-center gap-2 text-sky-400 font-semibold text-sm">
            <Plug className="h-4 w-4" aria-hidden="true" />
            <span>Observability Integrations</span>
          </div>
          <p className="text-xs text-slate-400">
            Configure Loki, Prometheus, and Tempo endpoints and verify read-only connectivity.
          </p>
        </Link>

        <Link
          href="/settings/models"
          className="p-5 rounded-lg border border-slate-800 bg-slate-900/60 hover:border-slate-700 space-y-2"
        >
          <div className="flex items-center gap-2 text-sky-400 font-semibold text-sm">
            <Cpu className="h-4 w-4" aria-hidden="true" />
            <span>AI Model Provider</span>
          </div>
          <p className="text-xs text-slate-400">
            Configure local (Ollama / LM Studio) or compatible LLM endpoints and test availability.
          </p>
        </Link>
      </div>
    </div>
  );
}
