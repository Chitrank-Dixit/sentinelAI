"""Specialized logical investigators for logs, metrics, traces, and deployments."""

from src.schemas.evidence import ProviderQuery, ProviderType
from src.schemas.investigation import InvestigationState
from src.schemas.service import ServiceRecord


def build_service_query(
    provider: ProviderType,
    service_name: str,
    state: InvestigationState,
    service_record: ServiceRecord | None = None,
) -> ProviderQuery:
    """Build a provider-specific query using Service Registry telemetry identifiers."""
    window = state.incident.time_window
    if provider == ProviderType.LOKI:
        if service_record and service_record.telemetry.loki_labels:
            label_pairs = ",".join(
                f'{k}="{v}"' for k, v in service_record.telemetry.loki_labels.items()
            )
            expr = f"{{{label_pairs}}}"
        else:
            expr = f'{{service="{service_name}"}}'
    elif provider == ProviderType.PROMETHEUS:
        if service_record and service_record.telemetry.prometheus_labels:
            label_pairs = ",".join(
                f'{k}="{v}"' for k, v in service_record.telemetry.prometheus_labels.items()
            )
            expr = f"up{{{label_pairs}}}"
        else:
            expr = f'up{{service="{service_name}"}}'
    elif provider == ProviderType.DEPLOYMENT:
        expr = f"service={service_name}"
    else:
        tempo_name = (
            service_record.telemetry.tempo_service_name
            if service_record and service_record.telemetry.tempo_service_name
            else service_name
        )
        expr = f'service.name="{tempo_name}"'

    return ProviderQuery(
        provider=provider,
        service=service_name,
        query_expr=expr,
        start_time=window.start_time,
        end_time=window.end_time,
    )
