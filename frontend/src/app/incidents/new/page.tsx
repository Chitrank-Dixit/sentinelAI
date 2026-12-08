"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { apiClient } from "@/lib/api/client";
import { generateIdempotencyKey } from "@/lib/utilities/url";

export default function NewIncidentPage() {
  const router = useRouter();
  const now = new Date();
  const thirtyMinsAgo = new Date(now.getTime() - 30 * 60 * 1000);

  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [severity, setSeverity] = useState("high");
  const [servicesInput, setServicesInput] = useState("");
  const [startTime, setStartTime] = useState(thirtyMinsAgo.toISOString().slice(0, 16));
  const [endTime, setEndTime] = useState(now.toISOString().slice(0, 16));
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [idempotencyKey] = useState(() => generateIdempotencyKey("inc"));

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const startIso = new Date(`${startTime}:00Z`).toISOString();
    const endIso = new Date(`${endTime}:00Z`).toISOString();
    if (new Date(endIso) <= new Date(startIso)) {
      setError("End time must be strictly after start time.");
      return;
    }

    const affectedServices = servicesInput
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

    setSubmitting(true);
    try {
      const created = await apiClient.createIncident(
        {
          title: title.trim(),
          description: description.trim(),
          severity,
          time_window: { start_time: startIso, end_time: endIso },
          affected_services: affectedServices,
          tags: [],
        },
        idempotencyKey
      );
      router.push(`/incidents/${created.incident_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create incident");
      setSubmitting(false);
    }
  };

  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-100">Create Incident</h1>
        <p className="text-sm text-slate-400">
          Zero-service incidents are permitted. All timestamps are normalized to UTC.
        </p>
      </div>

      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="p-6 rounded-lg border border-slate-800 bg-slate-900/60 space-y-4"
      >
        <label className="block text-xs text-slate-300 space-y-1">
          <span>Title *</span>
          <input
            type="text"
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g. Checkout API elevated 504 errors"
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
          />
        </label>

        <label className="block text-xs text-slate-300 space-y-1">
          <span>Description</span>
          <textarea
            rows={3}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
          />
        </label>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <label className="block text-xs text-slate-300 space-y-1">
            <span>Severity *</span>
            <select
              value={severity}
              onChange={(e) => setSeverity(e.target.value)}
              className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            >
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </label>

          <label className="block text-xs text-slate-300 space-y-1">
            <span>Affected Services (optional, comma-separated)</span>
            <input
              type="text"
              value={servicesInput}
              onChange={(e) => setServicesInput(e.target.value)}
              placeholder="checkout-api, orders-db"
              className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            />
          </label>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <label className="block text-xs text-slate-300 space-y-1">
            <span>Window Start (UTC) *</span>
            <input
              type="datetime-local"
              required
              value={startTime}
              onChange={(e) => setStartTime(e.target.value)}
              className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            />
          </label>
          <label className="block text-xs text-slate-300 space-y-1">
            <span>Window End (UTC) *</span>
            <input
              type="datetime-local"
              required
              value={endTime}
              onChange={(e) => setEndTime(e.target.value)}
              className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            />
          </label>
        </div>

        {error ? (
          <p role="alert" className="text-xs text-rose-300">
            {error}
          </p>
        ) : null}

        <div className="flex gap-3 pt-2">
          <button
            type="submit"
            disabled={submitting}
            className="px-4 py-2 rounded bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white disabled:opacity-50"
          >
            {submitting ? "Creating..." : "Create Incident"}
          </button>
          <button
            type="button"
            onClick={() => router.back()}
            className="px-4 py-2 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-200"
          >
            Cancel
          </button>
        </div>
      </form>
    </div>
  );
}
