import { ExternalLink } from "lucide-react";
import { isSafeHttpUrl } from "@/lib/utilities/url";

export function SafeExternalLink({
  href,
  label,
}: {
  href: string | null | undefined;
  label?: string;
}) {
  if (!href) {
    return <span className="text-xs text-slate-500">No source reference</span>;
  }
  if (!isSafeHttpUrl(href)) {
    return (
      <span className="text-xs font-mono text-slate-400 break-all" title="Non-HTTP reference">
        {label ?? href}
      </span>
    );
  }
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-1 text-xs text-sky-400 hover:text-sky-300 underline break-all focus:outline-none focus:ring-2 focus:ring-sky-400 rounded"
    >
      <span>{label ?? href}</span>
      <ExternalLink className="h-3 w-3 shrink-0" aria-hidden="true" />
    </a>
  );
}
