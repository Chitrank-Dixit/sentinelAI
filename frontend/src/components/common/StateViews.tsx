import { AlertTriangle, Inbox, Loader2, RefreshCw } from "lucide-react";
import type { ReactNode } from "react";

export function LoadingState({ label = "Loading..." }: { label?: string }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex items-center gap-2.5 p-6 rounded-lg border border-slate-800 bg-slate-900/50 text-slate-300"
    >
      <Loader2 className="h-4 w-4 animate-spin text-sky-400" aria-hidden="true" />
      <span className="text-sm">{label}</span>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="p-8 rounded-lg border border-dashed border-slate-700 bg-slate-900/30 text-center space-y-3">
      <Inbox className="h-8 w-8 mx-auto text-slate-400" aria-hidden="true" />
      <h3 className="text-base font-semibold text-slate-200">{title}</h3>
      <p className="text-sm text-slate-400 max-w-md mx-auto">{description}</p>
      {action ? <div className="pt-2">{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  title = "Unable to load data",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="p-4 rounded-lg border border-rose-500/40 bg-rose-950/30 text-rose-200 space-y-2"
    >
      <div className="flex items-center gap-2 font-semibold text-sm">
        <AlertTriangle className="h-4 w-4 text-rose-400 shrink-0" aria-hidden="true" />
        <span>{title}</span>
      </div>
      <p className="text-sm text-rose-200/90">{message}</p>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-rose-500/20 hover:bg-rose-500/30 text-xs font-medium text-rose-100 border border-rose-500/40 focus:outline-none focus:ring-2 focus:ring-rose-400"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Retry
        </button>
      ) : null}
    </div>
  );
}

export function PartialDataBanner({
  items,
}: {
  items: { provider: string; error_code: string; message: string }[];
}) {
  if (items.length === 0) return null;
  return (
    <div
      role="status"
      className="p-4 rounded-lg border border-amber-500/40 bg-amber-950/30 text-amber-200 space-y-1.5"
    >
      <div className="flex items-center gap-2 font-semibold text-sm">
        <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0" aria-hidden="true" />
        <span>Partial telemetry failure — missing sources are not treated as negative evidence</span>
      </div>
      <ul className="text-xs space-y-1 list-disc list-inside text-amber-200/90">
        {items.map((err, idx) => (
          <li key={`${err.provider}-${idx}`}>
            <strong>{err.provider}</strong> ({err.error_code}): {err.message}
          </li>
        ))}
      </ul>
    </div>
  );
}
