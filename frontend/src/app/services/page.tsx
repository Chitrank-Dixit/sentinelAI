"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { apiClient } from "@/lib/api/client";
import type { ServiceRecord } from "@/lib/validation/schemas";
import { EmptyState, ErrorState, LoadingState } from "@/components/common/StateViews";
import { StatusBadge } from "@/components/common/StatusBadge";

export default function ServicesPage() {
  const [services, setServices] = useState<ServiceRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [environment, setEnvironment] = useState("production");
  const [serviceType, setServiceType] = useState<"api" | "worker" | "database" | "cache" | "gateway" | "other">("api");
  const [description, setDescription] = useState("");

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setServices(await apiClient.listServices());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load services");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiClient.createService({
        name: name.trim(),
        description: description.trim(),
        environment: environment.trim(),
        service_type: serviceType,
        dependent_service_ids: [],
      });
      setName("");
      setDescription("");
      setShowCreate(false);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to register service");
    }
  };

  const handleToggleActive = async (svc: ServiceRecord) => {
    setError(null);
    try {
      const updated = await apiClient.setServiceActive(svc.service_id, !svc.active);
      setServices((prev) =>
        prev.map((item) => (item.service_id === updated.service_id ? updated : item))
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update service state");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-100">Service Registry</h1>
          <p className="text-sm text-slate-400">
            Manage monitored services, telemetry mappings, and activation status.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowCreate((v) => !v)}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white"
        >
          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          Register Service
        </button>
      </div>

      {showCreate ? (
        <form
          onSubmit={(e) => void handleCreate(e)}
          className="p-4 rounded-lg border border-slate-800 bg-slate-900/60 space-y-3 max-w-xl"
        >
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <label className="block text-xs text-slate-300 space-y-1">
              <span>Name *</span>
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full rounded bg-slate-950 border border-slate-700 px-2.5 py-1.5 text-sm text-slate-100"
              />
            </label>
            <label className="block text-xs text-slate-300 space-y-1">
              <span>Environment *</span>
              <input
                type="text"
                required
                value={environment}
                onChange={(e) => setEnvironment(e.target.value)}
                className="w-full rounded bg-slate-950 border border-slate-700 px-2.5 py-1.5 text-sm text-slate-100"
              />
            </label>
            <label className="block text-xs text-slate-300 space-y-1">
              <span>Type</span>
              <select
                value={serviceType}
                onChange={(e) => setServiceType(e.target.value as typeof serviceType)}
                className="w-full rounded bg-slate-950 border border-slate-700 px-2.5 py-1.5 text-sm text-slate-100"
              >
                <option value="api">API</option>
                <option value="worker">Worker</option>
                <option value="database">Database</option>
                <option value="cache">Cache</option>
                <option value="gateway">Gateway</option>
                <option value="other">Other</option>
              </select>
            </label>
          </div>
          <label className="block text-xs text-slate-300 space-y-1">
            <span>Description</span>
            <input
              type="text"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="w-full rounded bg-slate-950 border border-slate-700 px-2.5 py-1.5 text-sm text-slate-100"
            />
          </label>
          <button
            type="submit"
            className="px-4 py-1.5 rounded bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white"
          >
            Save Service
          </button>
        </form>
      ) : null}

      {loading ? <LoadingState label="Loading service registry..." /> : null}
      {error ? <ErrorState message={error} onRetry={() => void load()} /> : null}

      {!loading && !error && services.length === 0 ? (
        <EmptyState
          title="No services registered"
          description="Register services to associate telemetry identifiers with incidents."
        />
      ) : null}

      {!loading && !error && services.length > 0 ? (
        <div className="overflow-x-auto rounded-lg border border-slate-800">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900 text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-4 py-3">Name</th>
                <th className="px-4 py-3">Environment</th>
                <th className="px-4 py-3">Type</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800 bg-slate-950/60">
              {services.map((svc) => (
                <tr key={svc.service_id} className="hover:bg-slate-900/60">
                  <td className="px-4 py-3 font-medium">
                    <Link
                      href={`/services/${svc.service_id}`}
                      className="text-sky-300 hover:underline"
                    >
                      {svc.name}
                    </Link>
                  </td>
                  <td className="px-4 py-3 text-slate-300">{svc.environment}</td>
                  <td className="px-4 py-3 text-slate-300 uppercase">{svc.service_type}</td>
                  <td className="px-4 py-3">
                    <StatusBadge status={svc.active ? "completed" : "cancelled"} />
                  </td>
                  <td className="px-4 py-3">
                    <button
                      type="button"
                      onClick={() => void handleToggleActive(svc)}
                      className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
                    >
                      {svc.active ? "Deactivate" : "Activate"}
                    </button>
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
