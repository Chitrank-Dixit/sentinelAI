"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { apiClient } from "@/lib/api/client";
import { formatUtcTimestamp } from "@/lib/utilities/url";
import type { Incident } from "@/lib/validation/schemas";
import { EmptyState, ErrorState, LoadingState } from "@/components/common/StateViews";
import { SeverityBadge, StatusBadge } from "@/components/common/StatusBadge";

export default function IncidentsPage() {
  const [items, setItems] = useState<Incident[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async (targetCursor: string | null) => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.listIncidents({
        status: statusFilter || undefined,
        severity: severityFilter || undefined,
        limit: 20,
        cursor: targetCursor,
      });
      setItems(res.items);
      setNextCursor(res.pagination.next_cursor);
      setHasMore(res.pagination.has_more);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load incidents");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load(cursor);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter, severityFilter, cursor]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-100">Incidents</h1>
          <p className="text-sm text-slate-400">
            Manage incidents and initiate AI-assisted root-cause investigations.
          </p>
        </div>
        <Link
          href="/incidents/new"
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white"
        >
          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          Create Incident
        </Link>
      </div>

      <div className="flex flex-wrap gap-3 items-center justify-between">
        <div className="flex flex-wrap gap-3">
          <label className="text-xs text-slate-300 flex items-center gap-2">
            <span>Status</span>
            <select
              value={statusFilter}
              onChange={(e) => {
                setCursor(null);
                setStatusFilter(e.target.value);
              }}
              className="rounded bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-100"
            >
              <option value="">All</option>
              <option value="open">Open</option>
              <option value="investigating">Investigating</option>
              <option value="resolved">Resolved</option>
              <option value="closed">Closed</option>
            </select>
          </label>
          <label className="text-xs text-slate-300 flex items-center gap-2">
            <span>Severity</span>
            <select
              value={severityFilter}
              onChange={(e) => {
                setCursor(null);
                setSeverityFilter(e.target.value);
              }}
              className="rounded bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-100"
            >
              <option value="">All</option>
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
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

      {loading ? <LoadingState label="Loading incidents..." /> : null}
      {error ? <ErrorState message={error} onRetry={() => void load(cursor)} /> : null}

      {!loading && !error && items.length === 0 ? (
        <EmptyState
          title="No incidents found"
          description="No incidents matched the current filters."
          action={
            <Link
              href="/incidents/new"
              className="inline-block px-4 py-2 rounded bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white"
            >
              Create Incident
            </Link>
          }
        />
      ) : null}

      {!loading && !error && items.length > 0 ? (
        <div className="overflow-x-auto rounded-lg border border-slate-800">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-4 py-3">Title</th>
                <th className="px-4 py-3">Severity</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Services</th>
                <th className="px-4 py-3">Created</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800 bg-slate-950/60">
              {items.map((inc) => (
                <tr key={inc.incident_id} className="hover:bg-slate-900/60">
                  <td className="px-4 py-3 font-medium text-slate-100">
                    <Link
                      href={`/incidents/${inc.incident_id}`}
                      className="text-sky-300 hover:underline"
                    >
                      {inc.title}
                    </Link>
                  </td>
                  <td className="px-4 py-3">
                    <SeverityBadge severity={inc.severity} />
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge status={inc.status} />
                  </td>
                  <td className="px-4 py-3 text-slate-300">
                    {inc.affected_services.length > 0 ? inc.affected_services.join(", ") : "None"}
                  </td>
                  <td className="px-4 py-3 text-slate-400">
                    {formatUtcTimestamp(inc.created_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
