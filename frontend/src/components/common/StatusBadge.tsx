import {
  AlertCircle,
  CheckCircle2,
  Clock,
  HelpCircle,
  Loader2,
  PauseCircle,
  XCircle,
} from "lucide-react";

const STATUS_STYLES: Record<string, { label: string; classes: string; icon: "spin" | "ok" | "warn" | "err" | "pause" | "wait" }> = {
  open: { label: "Open", classes: "bg-sky-500/15 text-sky-300 border-sky-500/30", icon: "warn" },
  investigating: { label: "Investigating", classes: "bg-amber-500/15 text-amber-300 border-amber-500/30", icon: "spin" },
  resolved: { label: "Resolved", classes: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30", icon: "ok" },
  closed: { label: "Closed", classes: "bg-slate-700/40 text-slate-300 border-slate-600", icon: "ok" },
  pending: { label: "Pending", classes: "bg-slate-700/40 text-slate-300 border-slate-600", icon: "wait" },
  queued: { label: "Queued", classes: "bg-sky-500/15 text-sky-300 border-sky-500/30", icon: "wait" },
  running: { label: "Running", classes: "bg-amber-500/15 text-amber-300 border-amber-500/30", icon: "spin" },
  waiting_for_review: { label: "Waiting for Review", classes: "bg-violet-500/15 text-violet-300 border-violet-500/30", icon: "warn" },
  paused: { label: "Paused", classes: "bg-orange-500/15 text-orange-300 border-orange-500/30", icon: "pause" },
  completed: { label: "Completed", classes: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30", icon: "ok" },
  inconclusive: { label: "Inconclusive", classes: "bg-yellow-500/15 text-yellow-300 border-yellow-500/30", icon: "warn" },
  failed: { label: "Failed", classes: "bg-rose-500/15 text-rose-300 border-rose-500/30", icon: "err" },
  cancelled: { label: "Cancelled", classes: "bg-slate-700/40 text-slate-300 border-slate-600", icon: "err" },
};

const SEVERITY_STYLES: Record<string, string> = {
  critical: "bg-rose-500/20 text-rose-300 border-rose-500/40",
  high: "bg-orange-500/20 text-orange-300 border-orange-500/40",
  medium: "bg-amber-500/20 text-amber-300 border-amber-500/40",
  low: "bg-slate-700/50 text-slate-300 border-slate-600",
};

export function StatusBadge({ status }: { status: string }) {
  const cfg = STATUS_STYLES[status] ?? {
    label: status,
    classes: "bg-slate-800 text-slate-300 border-slate-700",
    icon: "wait" as const,
  };

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border ${cfg.classes}`}
    >
      {cfg.icon === "spin" && <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />}
      {cfg.icon === "ok" && <CheckCircle2 className="h-3 w-3" aria-hidden="true" />}
      {cfg.icon === "warn" && <AlertCircle className="h-3 w-3" aria-hidden="true" />}
      {cfg.icon === "err" && <XCircle className="h-3 w-3" aria-hidden="true" />}
      {cfg.icon === "pause" && <PauseCircle className="h-3 w-3" aria-hidden="true" />}
      {cfg.icon === "wait" && <Clock className="h-3 w-3" aria-hidden="true" />}
      <span>{cfg.label}</span>
    </span>
  );
}

export function SeverityBadge({ severity }: { severity: string }) {
  const classes = SEVERITY_STYLES[severity] ?? SEVERITY_STYLES.low;
  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-semibold uppercase tracking-wide border ${classes}`}
    >
      <HelpCircle className="h-3 w-3 sr-only" aria-hidden="true" />
      {severity}
    </span>
  );
}
