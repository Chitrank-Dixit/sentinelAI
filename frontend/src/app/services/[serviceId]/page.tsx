"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { apiClient } from "@/lib/api/client";
import type { ServiceRecord } from "@/lib/validation/schemas";
import { ErrorState, LoadingState } from "@/components/common/StateViews";
import { StatusBadge } from "@/components/common/StatusBadge";

export default function ServiceDetailPage() {
  const { serviceId } = useParams<{ serviceId: string }>();
  const [service, setService] = useState<ServiceRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      setLoading(true);
      try {
        setService(await apiClient.getService(serviceId));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load service");
      } finally {
        setLoading(false);
      }
    };
    void load();
  }, [serviceId]);

  if (loading) return <LoadingState label="Loading service details..." />;
  if (error) return <ErrorState message={error} />;
  if (!service) return null;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <span className="font-mono text-xs text-slate-400">{service.service_id}</span>
          <h1 className="text-2xl font-bold text-slate-100">{service.name}</h1>
          <p className="text-sm text-slate-300">{service.description || "No description."}</p>
        </div>
        <StatusBadge status={service.active ? "completed" : "cancelled"} />
      </div>

      <div className="p-4 rounded-lg border border-slate-800 bg-slate-900/60 space-y-2 text-xs">
        <p>
          <strong>Environment:</strong> {service.environment}
        </p>
        <p>
          <strong>Type:</strong> {service.service_type}
        </p>
        <p>
          <strong>Dependencies:</strong>{" "}
          {service.dependent_service_ids.length > 0
            ? service.dependent_service_ids.join(", ")
            : "None"}
        </p>
      </div>

      <Link href="/services" className="text-xs text-sky-400 hover:underline">
        ← Back to Service Registry
      </Link>
    </div>
  );
}
