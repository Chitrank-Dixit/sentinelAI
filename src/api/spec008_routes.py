"""SPEC-008 public (/api/v1) and internal (/internal/v1) REST + SSE endpoints."""

import asyncio
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from src.api.errors import ApiError, build_api_meta
from src.api.idempotency import IdempotencyStore, compute_payload_hash
from src.api.pagination import paginate_items
from src.api.routes import (
    _audit,
    _get_runner,
    _get_stores,
    get_model_integration,
    list_observability_integrations,
    test_model_integration,
    test_observability_integration,
    update_model_integration,
    update_observability_integration,
    verify_internal_token,
)
from src.engine.guardrails import InvalidTransitionError, validate_incident_transition
from src.engine.runner import (
    InvestigationConflictError,
    InvestigationNotFoundError,
)
from src.eval.runner import evaluate_scenario
from src.eval.scenarios import get_builtin_scenarios
from src.schemas.api import (
    ApiResponse,
    CancelInvestigationRequest,
    HealthCheckResponse,
    InternalDispatchAccepted,
    InternalDispatchRequest,
    InvestigationAccepted,
    InvestigationFeedbackRecord,
    InvestigationFeedbackRequest,
    PaginatedResponse,
    ResumeInvestigationRequest,
    ResyncRequiredPayload,
    SSEEventEnvelope,
)
from src.schemas.audit import AuditActionType, AuditEvent
from src.schemas.deployment import CreateDeploymentRequest, DeploymentEvent
from src.schemas.evaluation import EvaluationResult, RunEvaluationRequest, SyntheticScenario
from src.schemas.evidence import EvidenceItem, EvidenceSourceType, ProviderType
from src.schemas.incident import (
    CreateIncidentRequest,
    CreateInvestigationRequest,
    HumanReviewFeedback,
    Incident,
    IncidentFilterParams,
    IncidentSeverity,
    IncidentStatus,
    UpdateIncidentRequest,
)
from src.schemas.integrations import (
    ModelProviderInput,
    ModelProviderView,
    ObservabilityProviderInput,
    ObservabilityProviderView,
    ProviderConnectivityResult,
)
from src.schemas.investigation import (
    Hypothesis,
    InvestigationEvent,
    InvestigationEventType,
    InvestigationState,
    InvestigationStatus,
    RCAReport,
)
from src.schemas.ops import HealthProbeResponse
from src.schemas.service import CreateServiceRequest, ServiceRecord, UpdateServiceRequest
from src.security.auth import require_auth

spec008_probe_router = APIRouter()
api_v1_router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_auth)])
internal_v1_router = APIRouter(
    prefix="/internal/v1",
    dependencies=[Depends(verify_internal_token)],
)

_TERMINAL_STATUSES = {
    InvestigationStatus.COMPLETED,
    InvestigationStatus.INCONCLUSIVE,
    InvestigationStatus.CANCELLED,
    InvestigationStatus.FAILED,
}


def _get_idempotency_store(request: Request) -> IdempotencyStore:
    return request.app.state.idempotency_store


def _check_idempotency(
    request: Request,
    *,
    operation: str,
    key: str | None,
    payload: Any,
) -> tuple[str | None, JSONResponse | None]:
    if not key:
        return None, None
    payload_hash = compute_payload_hash(payload)
    cached = _get_idempotency_store(request).lookup(
        scope="default",
        operation=operation,
        key=key,
        payload_hash=payload_hash,
    )
    if cached is not None:
        return payload_hash, JSONResponse(status_code=cached.status_code, content=cached.body)
    return payload_hash, None


def _save_idempotency(
    request: Request,
    *,
    operation: str,
    key: str | None,
    payload_hash: str | None,
    status_code: int,
    body: dict[str, Any],
) -> None:
    if key and payload_hash:
        _get_idempotency_store(request).store(
            scope="default",
            operation=operation,
            key=key,
            payload_hash=payload_hash,
            status_code=status_code,
            body=body,
        )


def _envelope(request: Request, data: Any) -> dict[str, Any]:
    return {"data": data, "meta": build_api_meta(request).model_dump(mode="json")}


def _paginated_envelope(request: Request, items: list[Any], pagination: Any) -> dict[str, Any]:
    return {
        "data": items,
        "pagination": pagination.model_dump(mode="json"),
        "meta": build_api_meta(request).model_dump(mode="json"),
    }


async def _build_readiness_response(request: Request) -> JSONResponse:
    cfg = request.app.state.config
    stores = _get_stores(request)
    shutting_down = bool(getattr(request.app.state, "shutting_down", False))
    migration_ready = bool(getattr(request.app.state, "migration_ready", True))
    db_status: str = "healthy"
    try:
        await stores.incidents.list_filtered()
    except Exception:
        db_status = "unhealthy"

    model_status = (
        "healthy" if cfg.model.provider.value == "mock" or cfg.model.base_url else "degraded"
    )
    checks = {
        "database": db_status,
        "checkpoint_store": db_status,
        "migrations": "healthy" if migration_ready else "unhealthy",
        "lifecycle": "unhealthy" if shutting_down else "healthy",
        "model_provider": model_status,
    }
    if db_status == "unhealthy" or not migration_ready or shutting_down:
        body = HealthCheckResponse(status="not_ready", version=cfg.version, checks=checks)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=body.model_dump(mode="json")
        )

    body = HealthCheckResponse(status="ready", version=cfg.version, checks=checks)
    return JSONResponse(status_code=status.HTTP_200_OK, content=body.model_dump(mode="json"))


# ---------------------------------------------------------------------------
# Health & Readiness Probes (SPEC-008 §16, SPEC-013 §12)
# ---------------------------------------------------------------------------


@spec008_probe_router.get("/healthz", response_model=HealthProbeResponse)
async def liveness_healthz(request: Request) -> HealthProbeResponse:
    """Process liveness probe (unauthenticated, independent of external providers)."""
    cfg = request.app.state.config
    return HealthProbeResponse(
        status="alive",
        version=cfg.version,
        build_id=cfg.build_id,
        checks={"process": "healthy"},
    )


@spec008_probe_router.get("/readyz", response_model=HealthCheckResponse)
async def readiness_readyz(request: Request) -> JSONResponse:
    """Canonical readiness probe (unauthenticated, 200 or 503)."""
    return await _build_readiness_response(request)


@spec008_probe_router.get("/api/v1/health", response_model=HealthCheckResponse)
async def public_api_v1_health(request: Request) -> JSONResponse:
    """Public API readiness probe (unauthenticated, 200 or 503)."""
    return await _build_readiness_response(request)


@spec008_probe_router.get("/metrics")
async def prometheus_metrics(request: Request) -> Response:
    """Prometheus text exposition endpoint for internal metrics (SPEC-014 §7)."""
    cfg = request.app.state.config
    if not cfg.otel.prometheus_metrics_enabled:
        return Response(status_code=status.HTTP_404_NOT_FOUND)
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@spec008_probe_router.get("/ready", response_model=HealthCheckResponse)
async def public_readiness(request: Request) -> JSONResponse:
    """Public readiness probe (unauthenticated)."""
    return await _build_readiness_response(request)


@spec008_probe_router.get("/internal/v1/health", response_model=HealthCheckResponse)
async def internal_liveness(request: Request) -> HealthCheckResponse:
    """Internal process liveness probe (unauthenticated)."""
    cfg = request.app.state.config
    return HealthCheckResponse(status="alive", version=cfg.version, checks={"process": "healthy"})


@spec008_probe_router.get("/internal/v1/ready", response_model=HealthCheckResponse)
async def internal_readiness(request: Request) -> JSONResponse:
    """Internal readiness probe (unauthenticated)."""
    return await _build_readiness_response(request)


# ---------------------------------------------------------------------------
# Public Incident APIs (SPEC-008 §7.1)
# ---------------------------------------------------------------------------


@api_v1_router.post(
    "/incidents",
    response_model=ApiResponse[Incident],
    status_code=status.HTTP_201_CREATED,
)
async def create_incident_v1(
    payload: CreateIncidentRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    """Create a standalone incident with optional Idempotency-Key protection."""
    payload_dict = payload.model_dump(mode="json")
    payload_hash, cached = _check_idempotency(
        request, operation="create_incident", key=idempotency_key, payload=payload_dict
    )
    if cached is not None:
        return cached

    stores = _get_stores(request)
    incident_id = f"inc-{uuid4().hex[:12]}"
    incident = Incident(
        incident_id=incident_id,
        title=payload.title,
        description=payload.description,
        severity=payload.severity,
        status=IncidentStatus.OPEN,
        time_window=payload.time_window,
        affected_services=payload.affected_services,
        tags=payload.tags,
        metadata=payload.metadata,
    )
    await stores.incidents.save(incident)
    await _audit(request, AuditActionType.INCIDENT_CREATED, "user", "incident", incident_id)
    body = _envelope(request, incident.model_dump(mode="json"))
    _save_idempotency(
        request,
        operation="create_incident",
        key=idempotency_key,
        payload_hash=payload_hash,
        status_code=status.HTTP_201_CREATED,
        body=body,
    )
    return JSONResponse(status_code=status.HTTP_201_CREATED, content=body)


@api_v1_router.get("/incidents", response_model=PaginatedResponse[Incident])
async def list_incidents_v1(
    request: Request,
    status_filter: Annotated[IncidentStatus | None, Query(alias="status")] = None,
    severity: Annotated[IncidentSeverity | None, Query()] = None,
    service: str | None = Query(default=None),
    sort: str = Query(default="-created_at"),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> JSONResponse:
    """List incidents with bounded cursor pagination and allowlisted sorting."""
    allowed_sorts = {
        "created_at",
        "-created_at",
        "updated_at",
        "-updated_at",
        "severity",
        "-severity",
    }
    if sort not in allowed_sorts:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_sort",
            f"Unsupported sort parameter '{sort}'.",
        )
    stores = _get_stores(request)
    items = await stores.incidents.list_filtered(
        IncidentFilterParams(status=status_filter, severity=severity, service=service)
    )
    reverse = sort.startswith("-")
    field = sort.lstrip("-")
    page, pagination = paginate_items(
        items,
        limit=limit,
        cursor=cursor,
        sort_key=lambda inc: (str(getattr(inc, field)), inc.incident_id),
        reverse=reverse,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_paginated_envelope(
            request, [item.model_dump(mode="json") for item in page], pagination
        ),
    )


@api_v1_router.get("/incidents/{incident_id}", response_model=ApiResponse[Incident])
async def get_incident_v1(incident_id: str, request: Request) -> JSONResponse:
    """Retrieve a single incident by ID."""
    stores = _get_stores(request)
    incident = await stores.incidents.get(incident_id)
    if incident is None:
        raise ApiError(
            status.HTTP_404_NOT_FOUND, "not_found", f"Incident '{incident_id}' not found"
        )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, incident.model_dump(mode="json")),
    )


@api_v1_router.patch("/incidents/{incident_id}", response_model=ApiResponse[Incident])
async def update_incident_v1(
    incident_id: str, payload: UpdateIncidentRequest, request: Request
) -> JSONResponse:
    """Update incident fields with SPEC-002 lifecycle validation."""
    stores = _get_stores(request)
    existing = await stores.incidents.get(incident_id)
    if existing is None:
        raise ApiError(
            status.HTTP_404_NOT_FOUND, "not_found", f"Incident '{incident_id}' not found"
        )
    updates = payload.model_dump(exclude_none=True)
    if "status" in updates and updates["status"] != existing.status:
        try:
            validate_incident_transition(existing.status, updates["status"])
        except InvalidTransitionError as exc:
            raise ApiError(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_transition", str(exc)
            ) from exc
    updates["updated_at"] = datetime.now(UTC)
    updated = existing.model_copy(update=updates)
    await stores.incidents.save(updated)
    await _audit(request, AuditActionType.INCIDENT_UPDATED, "user", "incident", incident_id)
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, updated.model_dump(mode="json")),
    )


# ---------------------------------------------------------------------------
# Public Service APIs (SPEC-008 §7.2)
# ---------------------------------------------------------------------------


@api_v1_router.post(
    "/services",
    response_model=ApiResponse[ServiceRecord],
    status_code=status.HTTP_201_CREATED,
)
async def create_service_v1(payload: CreateServiceRequest, request: Request) -> JSONResponse:
    """Register a service."""
    stores = _get_stores(request)
    svc_id = f"svc-{uuid4().hex[:12]}"
    record = ServiceRecord(
        service_id=svc_id,
        name=payload.name,
        description=payload.description,
        environment=payload.environment,
        service_type=payload.service_type,
        telemetry=payload.telemetry,
        dependent_service_ids=payload.dependent_service_ids,
    )
    await stores.services.save(record)
    await _audit(request, AuditActionType.SERVICE_MODIFIED, "user", "service", svc_id)
    return JSONResponse(
        status_code=status.HTTP_201_CREATED,
        content=_envelope(request, record.model_dump(mode="json")),
    )


@api_v1_router.get("/services", response_model=PaginatedResponse[ServiceRecord])
async def list_services_v1(
    request: Request,
    active_only: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> JSONResponse:
    """List registered services with bounded pagination."""
    stores = _get_stores(request)
    items = await stores.services.list_all(active_only=active_only)
    page, pagination = paginate_items(
        items,
        limit=limit,
        cursor=cursor,
        sort_key=lambda svc: (svc.name, svc.service_id),
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_paginated_envelope(
            request, [item.model_dump(mode="json") for item in page], pagination
        ),
    )


@api_v1_router.get("/services/{service_id}", response_model=ApiResponse[ServiceRecord])
async def get_service_v1(service_id: str, request: Request) -> JSONResponse:
    """Retrieve a service by ID."""
    stores = _get_stores(request)
    svc = await stores.services.get(service_id)
    if svc is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", f"Service '{service_id}' not found")
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, svc.model_dump(mode="json")),
    )


@api_v1_router.patch("/services/{service_id}", response_model=ApiResponse[ServiceRecord])
async def update_service_v1(
    service_id: str, payload: UpdateServiceRequest, request: Request
) -> JSONResponse:
    """Update a registered service."""
    stores = _get_stores(request)
    existing = await stores.services.get(service_id)
    if existing is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", f"Service '{service_id}' not found")
    updates = payload.model_dump(exclude_none=True)
    updates["updated_at"] = datetime.now(UTC)
    updated = existing.model_copy(update=updates)
    await stores.services.save(updated)
    await _audit(request, AuditActionType.SERVICE_MODIFIED, "user", "service", service_id)
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, updated.model_dump(mode="json")),
    )


async def _set_service_active_v1(
    service_id: str,
    *,
    active: bool,
    request: Request,
    idempotency_key: str | None,
) -> JSONResponse:
    op = f"service_active:{service_id}:{active}"
    payload_hash, cached = _check_idempotency(
        request, operation=op, key=idempotency_key, payload={"active": active}
    )
    if cached is not None:
        return cached

    stores = _get_stores(request)
    existing = await stores.services.get(service_id)
    if existing is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", f"Service '{service_id}' not found")
    updated = existing.model_copy(update={"active": active, "updated_at": datetime.now(UTC)})
    await stores.services.save(updated)
    await _audit(
        request,
        AuditActionType.SERVICE_MODIFIED,
        "user",
        "service",
        service_id,
        {"active": str(active).lower()},
    )
    body = _envelope(request, updated.model_dump(mode="json"))
    _save_idempotency(
        request,
        operation=op,
        key=idempotency_key,
        payload_hash=payload_hash,
        status_code=status.HTTP_200_OK,
        body=body,
    )
    return JSONResponse(status_code=status.HTTP_200_OK, content=body)


@api_v1_router.post(
    "/services/{service_id}/activate",
    response_model=ApiResponse[ServiceRecord],
)
async def activate_service_v1(
    service_id: str,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    """Activate a registered service (UC-004, FR-037)."""
    return await _set_service_active_v1(
        service_id, active=True, request=request, idempotency_key=idempotency_key
    )


@api_v1_router.post(
    "/services/{service_id}/deactivate",
    response_model=ApiResponse[ServiceRecord],
)
async def deactivate_service_v1(
    service_id: str,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    """Deactivate a registered service (UC-004, FR-037)."""
    return await _set_service_active_v1(
        service_id, active=False, request=request, idempotency_key=idempotency_key
    )


@api_v1_router.get(
    "/investigations",
    response_model=PaginatedResponse[InvestigationState],
)
async def list_investigations_v1(
    request: Request,
    status_filter: Annotated[InvestigationStatus | None, Query(alias="status")] = None,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> JSONResponse:
    """List investigations across all incidents with bounded cursor pagination."""
    stores = _get_stores(request)
    items = await stores.investigations.list_all()
    if status_filter is not None:
        items = [inv for inv in items if inv.status == status_filter]
    page, pagination = paginate_items(
        items,
        limit=limit,
        cursor=cursor,
        sort_key=lambda inv: (inv.created_at, inv.investigation_id),
        reverse=True,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_paginated_envelope(
            request, [item.model_dump(mode="json") for item in page], pagination
        ),
    )


# ---------------------------------------------------------------------------


@api_v1_router.post(
    "/incidents/{incident_id}/investigations",
    response_model=ApiResponse[InvestigationAccepted],
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_investigation_v1(
    incident_id: str,
    request: Request,
    payload: CreateInvestigationRequest | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    """Create and queue an asynchronous investigation for an existing incident."""
    req_payload = payload or CreateInvestigationRequest(incident_id=incident_id)
    if req_payload.incident_id and req_payload.incident_id != incident_id:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "incident_id_mismatch",
            "Path incident_id does not match request body incident_id.",
        )
    effective_req = req_payload.model_copy(update={"incident_id": incident_id})
    payload_hash, cached = _check_idempotency(
        request,
        operation=f"create_investigation:{incident_id}",
        key=idempotency_key,
        payload=effective_req.model_dump(mode="json"),
    )
    if cached is not None:
        return cached

    runner = _get_runner(request)
    try:
        state = await runner.start_investigation(effective_req)
    except InvestigationNotFoundError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", str(exc)) from exc
    except InvestigationConflictError as exc:
        raise ApiError(status.HTTP_409_CONFLICT, "conflict", str(exc)) from exc

    accepted = InvestigationAccepted(
        investigation_id=state.investigation_id,
        incident_id=state.incident.incident_id,
        status=state.status,
    )
    body = _envelope(request, accepted.model_dump(mode="json"))
    _save_idempotency(
        request,
        operation=f"create_investigation:{incident_id}",
        key=idempotency_key,
        payload_hash=payload_hash,
        status_code=status.HTTP_202_ACCEPTED,
        body=body,
    )
    return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=body)


@api_v1_router.get(
    "/incidents/{incident_id}/investigations",
    response_model=PaginatedResponse[InvestigationState],
)
async def list_incident_investigations_v1(
    incident_id: str,
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> JSONResponse:
    """List investigations belonging to an incident."""
    stores = _get_stores(request)
    if await stores.incidents.get(incident_id) is None:
        raise ApiError(
            status.HTTP_404_NOT_FOUND, "not_found", f"Incident '{incident_id}' not found"
        )
    all_invs = await stores.investigations.list_all()
    filtered = [inv for inv in all_invs if inv.incident.incident_id == incident_id]
    page, pagination = paginate_items(
        filtered,
        limit=limit,
        cursor=cursor,
        sort_key=lambda inv: (inv.created_at, inv.investigation_id),
        reverse=True,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_paginated_envelope(
            request, [item.model_dump(mode="json") for item in page], pagination
        ),
    )


@api_v1_router.get(
    "/investigations/{investigation_id}",
    response_model=ApiResponse[InvestigationState],
)
async def get_investigation_v1(investigation_id: str, request: Request) -> JSONResponse:
    """Retrieve authoritative investigation state."""
    runner = _get_runner(request)
    try:
        state = await runner.get_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", str(exc)) from exc
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, state.model_dump(mode="json")),
    )


@api_v1_router.get("/investigations/{investigation_id}/events")
async def stream_investigation_events_v1(
    investigation_id: str,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
) -> StreamingResponse:
    """Stream SPEC-008 SSEEventEnvelope events with Last-Event-ID replay and resync_required."""
    runner = _get_runner(request)
    cfg = request.app.state.config
    correlation_id = build_api_meta(request).correlation_id
    try:
        current = await runner.get_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", str(exc)) from exc

    queue = runner.subscribe(investigation_id)
    replay_since: int | None = None
    if last_event_id is not None:
        try:
            replay_since = int(last_event_id)
        except ValueError:
            replay_since = None

    def _format_sse(ev: InvestigationEvent) -> str:
        envelope = SSEEventEnvelope(
            investigation_id=ev.investigation_id,
            correlation_id=correlation_id,
            sequence_id=ev.sequence_id,
            timestamp=ev.timestamp,
            type=ev.event_type,
            data={
                "status": ev.status.value,
                "step": ev.step,
                "message": ev.message,
                **ev.metadata,
            },
        )
        return (
            f"id: {ev.sequence_id}\n"
            f"event: {ev.event_type.value}\n"
            f"data: {envelope.model_dump_json()}\n\n"
        )

    async def event_stream() -> AsyncIterator[str]:
        started = time.monotonic()
        try:
            if replay_since is not None:
                missed, gap, latest_seq = runner.check_event_retention(
                    investigation_id, replay_since
                )
                if gap:
                    resync = ResyncRequiredPayload(latest_sequence_id=latest_seq)
                    yield (
                        f"id: {latest_seq}\n"
                        f"event: {InvestigationEventType.RESYNC_REQUIRED.value}\n"
                        f"data: {resync.model_dump_json()}\n\n"
                    )
                    return
                for ev in missed:
                    yield _format_sse(ev)
            else:
                for ev in runner.get_events_since(investigation_id, 0):
                    yield _format_sse(ev)

            if current.status in _TERMINAL_STATUSES:
                return

            while (time.monotonic() - started) < cfg.sse_max_lifetime_seconds:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=cfg.sse_heartbeat_seconds)
                    yield _format_sse(ev)
                    if ev.status in _TERMINAL_STATUSES:
                        break
                except TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            runner.unsubscribe(investigation_id, queue)

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@api_v1_router.get(
    "/investigations/{investigation_id}/evidence",
    response_model=PaginatedResponse[EvidenceItem],
)
async def list_investigation_evidence_v1(
    investigation_id: str,
    request: Request,
    source_type: Annotated[EvidenceSourceType | None, Query()] = None,
    provider: Annotated[ProviderType | None, Query()] = None,
    service: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> JSONResponse:
    """List bounded, filtered evidence items for an investigation."""
    runner = _get_runner(request)
    try:
        state = await runner.get_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", str(exc)) from exc

    items = state.evidence
    if source_type is not None:
        items = [e for e in items if e.source_type == source_type]
    if provider is not None:
        items = [e for e in items if e.provenance.provider == provider]
    if service is not None:
        items = [e for e in items if e.service == service]

    page, pagination = paginate_items(
        items,
        limit=limit,
        cursor=cursor,
        sort_key=lambda ev: (ev.collected_at, ev.evidence_id),
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_paginated_envelope(
            request, [item.model_dump(mode="json") for item in page], pagination
        ),
    )


@api_v1_router.get(
    "/investigations/{investigation_id}/hypotheses",
    response_model=PaginatedResponse[Hypothesis],
)
async def list_investigation_hypotheses_v1(
    investigation_id: str,
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> JSONResponse:
    """List generated hypotheses for an investigation."""
    runner = _get_runner(request)
    try:
        state = await runner.get_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", str(exc)) from exc

    page, pagination = paginate_items(
        state.hypotheses,
        limit=limit,
        cursor=cursor,
        sort_key=lambda h: (-h.confidence, h.hypothesis_id),
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_paginated_envelope(
            request, [item.model_dump(mode="json") for item in page], pagination
        ),
    )


@api_v1_router.get("/investigations/{investigation_id}/report")
async def get_latest_report_v1(
    investigation_id: str,
    request: Request,
    accept: str = Header(default="application/json", alias="Accept"),
) -> Response:
    """Retrieve latest RCA report (JSON envelope or text/markdown via Accept header)."""
    runner = _get_runner(request)
    try:
        state = await runner.get_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", str(exc)) from exc
    if state.report is None:
        raise ApiError(
            status.HTTP_404_NOT_FOUND,
            "report_not_found",
            "RCA report has not been generated yet.",
        )
    if "text/markdown" in accept.lower():
        return PlainTextResponse(content=state.report.to_markdown(), media_type="text/markdown")
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, state.report.model_dump(mode="json")),
    )


@api_v1_router.get("/investigations/{investigation_id}/report/markdown")
async def export_report_markdown_v1(investigation_id: str, request: Request) -> PlainTextResponse:
    """Export latest RCA report as Markdown (FR-163)."""
    runner = _get_runner(request)
    try:
        state = await runner.get_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", str(exc)) from exc
    if state.report is None:
        raise ApiError(
            status.HTTP_404_NOT_FOUND,
            "report_not_found",
            "RCA report has not been generated yet.",
        )
    return PlainTextResponse(content=state.report.to_markdown(), media_type="text/markdown")


@api_v1_router.get(
    "/investigations/{investigation_id}/reports",
    response_model=PaginatedResponse[RCAReport],
)
async def list_report_versions_v1(
    investigation_id: str,
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> JSONResponse:
    """List historical RCA report versions for an investigation."""
    runner = _get_runner(request)
    try:
        state = await runner.get_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", str(exc)) from exc

    versions = list(state.report_versions)
    if state.report is not None and all(r.report_id != state.report.report_id for r in versions):
        versions.append(state.report)
    page, pagination = paginate_items(
        versions,
        limit=limit,
        cursor=cursor,
        sort_key=lambda r: (r.version, r.report_id),
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_paginated_envelope(
            request, [item.model_dump(mode="json") for item in page], pagination
        ),
    )


@api_v1_router.get(
    "/investigations/{investigation_id}/reports/{report_id}",
    response_model=ApiResponse[RCAReport],
)
async def get_report_version_v1(
    investigation_id: str, report_id: str, request: Request
) -> JSONResponse:
    """Retrieve a specific historical RCA report version by report_id."""
    runner = _get_runner(request)
    try:
        state = await runner.get_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", str(exc)) from exc

    versions = list(state.report_versions)
    if state.report is not None and all(r.report_id != state.report.report_id for r in versions):
        versions.append(state.report)
    match = next((r for r in versions if r.report_id == report_id), None)
    if match is None:
        raise ApiError(
            status.HTTP_404_NOT_FOUND,
            "report_not_found",
            f"Report '{report_id}' not found for investigation '{investigation_id}'.",
        )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, match.model_dump(mode="json")),
    )


@api_v1_router.post(
    "/investigations/{investigation_id}/resume",
    response_model=ApiResponse[InvestigationState],
    status_code=status.HTTP_202_ACCEPTED,
)
async def resume_investigation_v1(
    investigation_id: str,
    request: Request,
    payload: ResumeInvestigationRequest | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    """Resume a paused, failed, or cancelled investigation from its durable checkpoint."""
    req_body = (payload or ResumeInvestigationRequest()).model_dump(mode="json")
    payload_hash, cached = _check_idempotency(
        request,
        operation=f"resume:{investigation_id}",
        key=idempotency_key,
        payload=req_body,
    )
    if cached is not None:
        return cached

    runner = _get_runner(request)
    try:
        state = await runner.resume_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", str(exc)) from exc
    except InvestigationConflictError as exc:
        raise ApiError(status.HTTP_409_CONFLICT, "conflict", str(exc)) from exc

    body = _envelope(request, state.model_dump(mode="json"))
    _save_idempotency(
        request,
        operation=f"resume:{investigation_id}",
        key=idempotency_key,
        payload_hash=payload_hash,
        status_code=status.HTTP_202_ACCEPTED,
        body=body,
    )
    return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=body)


@api_v1_router.post(
    "/investigations/{investigation_id}/cancel",
    response_model=ApiResponse[InvestigationState],
)
async def cancel_investigation_v1(
    investigation_id: str,
    request: Request,
    payload: CancelInvestigationRequest | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    """Cooperatively cancel an investigation (idempotent)."""
    req_body = (payload or CancelInvestigationRequest()).model_dump(mode="json")
    payload_hash, cached = _check_idempotency(
        request,
        operation=f"cancel:{investigation_id}",
        key=idempotency_key,
        payload=req_body,
    )
    if cached is not None:
        return cached

    runner = _get_runner(request)
    try:
        prior = await runner.get_investigation(investigation_id)
        already_cancelled = prior.status == InvestigationStatus.CANCELLED
        state = await runner.cancel_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", str(exc)) from exc
    except InvestigationConflictError as exc:
        raise ApiError(status.HTTP_409_CONFLICT, "conflict", str(exc)) from exc

    http_status = status.HTTP_200_OK if already_cancelled else status.HTTP_202_ACCEPTED
    body = _envelope(request, state.model_dump(mode="json"))
    _save_idempotency(
        request,
        operation=f"cancel:{investigation_id}",
        key=idempotency_key,
        payload_hash=payload_hash,
        status_code=http_status,
        body=body,
    )
    return JSONResponse(status_code=http_status, content=body)


@api_v1_router.post(
    "/investigations/{investigation_id}/review",
    response_model=ApiResponse[InvestigationState],
)
async def submit_review_v1(
    investigation_id: str,
    feedback: HumanReviewFeedback,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    """Submit human review bound to report_version with max_review_cycles enforcement."""
    effective_feedback = (
        feedback.model_copy(update={"idempotency_key": idempotency_key})
        if idempotency_key and not feedback.idempotency_key
        else feedback
    )
    runner = _get_runner(request)
    try:
        state = await runner.submit_review(investigation_id, effective_feedback)
    except InvestigationNotFoundError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", str(exc)) from exc
    except InvestigationConflictError as exc:
        raise ApiError(status.HTTP_409_CONFLICT, "conflict", str(exc)) from exc

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, state.model_dump(mode="json")),
    )


@api_v1_router.post(
    "/investigations/{investigation_id}/feedback",
    response_model=ApiResponse[InvestigationFeedbackRecord],
    status_code=status.HTTP_201_CREATED,
)
async def submit_feedback_v1(
    investigation_id: str,
    payload: InvestigationFeedbackRequest,
    request: Request,
) -> JSONResponse:
    """Submit non-mutating investigation feedback bound to a report version."""
    runner = _get_runner(request)
    record = InvestigationFeedbackRecord(
        investigation_id=investigation_id,
        report_id=payload.report_id,
        report_version=payload.report_version,
        category=payload.category,
        rating=payload.rating,
        comments=payload.comments,
    )
    try:
        saved = await runner.submit_feedback(investigation_id, record)
    except InvestigationNotFoundError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", str(exc)) from exc
    return JSONResponse(
        status_code=status.HTTP_201_CREATED,
        content=_envelope(request, saved.model_dump(mode="json")),
    )


# ---------------------------------------------------------------------------
# Public Evaluations, Audit & Metrics APIs (SPEC-008 §7.9)
# ---------------------------------------------------------------------------


@api_v1_router.get(
    "/evaluations/scenarios",
    response_model=PaginatedResponse[SyntheticScenario],
)
async def list_evaluation_scenarios_v1(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> JSONResponse:
    """List built-in synthetic evaluation scenarios."""
    scenarios = get_builtin_scenarios()
    page, pagination = paginate_items(
        scenarios,
        limit=limit,
        cursor=cursor,
        sort_key=lambda s: s.scenario_id,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_paginated_envelope(
            request, [item.model_dump(mode="json") for item in page], pagination
        ),
    )


@api_v1_router.get(
    "/evaluations/runs",
    response_model=PaginatedResponse[EvaluationResult],
)
async def list_evaluation_runs_v1(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> JSONResponse:
    """List persisted synthetic evaluation run results."""
    stores = _get_stores(request)
    runs = await stores.evaluations.list_results()
    page, pagination = paginate_items(
        runs,
        limit=limit,
        cursor=cursor,
        sort_key=lambda r: (r.evaluated_at, r.investigation_id),
        reverse=True,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_paginated_envelope(
            request, [item.model_dump(mode="json") for item in page], pagination
        ),
    )


@api_v1_router.post(
    "/evaluations/runs",
    response_model=ApiResponse[list[EvaluationResult]],
    status_code=status.HTTP_201_CREATED,
)
async def run_evaluations_v1(
    request: Request,
    payload: RunEvaluationRequest | None = None,
) -> JSONResponse:
    """Run synthetic incident scenarios and persist evaluation results."""
    stores = _get_stores(request)
    scenarios = get_builtin_scenarios()
    if payload and payload.scenario_id:
        scenarios = [s for s in scenarios if s.scenario_id == payload.scenario_id]
        if not scenarios:
            raise ApiError(
                status.HTTP_404_NOT_FOUND,
                "scenario_not_found",
                "No matching evaluation scenarios found.",
            )
    results: list[EvaluationResult] = []
    for scenario in scenarios:
        res = await evaluate_scenario(scenario)
        await stores.evaluations.save_result(res)
        results.append(res)
    await _audit(
        request,
        AuditActionType.EVALUATION_RUN,
        "user",
        "evaluation",
        ",".join(r.investigation_id for r in results),
    )
    return JSONResponse(
        status_code=status.HTTP_201_CREATED,
        content=_envelope(request, [r.model_dump(mode="json") for r in results]),
    )


@api_v1_router.get("/audit-events", response_model=PaginatedResponse[AuditEvent])
async def list_audit_events_v1(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> JSONResponse:
    """List immutable audit events with bounded pagination."""
    stores = _get_stores(request)
    events = await stores.audit.list_recent(limit=1000)
    page, pagination = paginate_items(
        events,
        limit=limit,
        cursor=cursor,
        sort_key=lambda e: (e.occurred_at, e.audit_id),
        reverse=True,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_paginated_envelope(
            request, [item.model_dump(mode="json") for item in page], pagination
        ),
    )


@api_v1_router.get("/metrics", response_model=ApiResponse[dict[str, int]])
async def get_metrics_v1(request: Request) -> JSONResponse:
    """Return operational metrics wrapped in standard SPEC-008 envelope."""
    stores = _get_stores(request)
    incidents = await stores.incidents.list_filtered()
    investigations = await stores.investigations.list_all()
    evaluations = await stores.evaluations.list_results()
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(
            request,
            {
                "incidents_total": len(incidents),
                "investigations_total": len(investigations),
                "evaluations_total": len(evaluations),
            },
        ),
    )


# ---------------------------------------------------------------------------
# Public Integrations APIs (UC-002, UC-003, SPEC-008 v1.1 §7.9)
# ---------------------------------------------------------------------------


@api_v1_router.get(
    "/integrations/observability",
    response_model=ApiResponse[list[ObservabilityProviderView]],
)
async def list_observability_integrations_v1(request: Request) -> JSONResponse:
    """List observability provider configurations with secrets masked."""
    views = await list_observability_integrations(request)
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, [v.model_dump(mode="json") for v in views]),
    )


@api_v1_router.put(
    "/integrations/observability/{provider}",
    response_model=ApiResponse[ObservabilityProviderView],
)
async def update_observability_integration_v1(
    provider: ProviderType,
    payload: ObservabilityProviderInput,
    request: Request,
) -> JSONResponse:
    """Configure an observability provider at runtime."""
    view = await update_observability_integration(provider, payload, request)
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, view.model_dump(mode="json")),
    )


@api_v1_router.post(
    "/integrations/observability/{provider}/test",
    response_model=ApiResponse[ProviderConnectivityResult],
)
async def test_observability_integration_v1(
    provider: ProviderType,
    request: Request,
) -> JSONResponse:
    """Test connectivity to a configured observability provider."""
    res = await test_observability_integration(provider, request)
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, res.model_dump(mode="json")),
    )


@api_v1_router.get(
    "/integrations/model",
    response_model=ApiResponse[ModelProviderView],
)
async def get_model_integration_v1(request: Request) -> JSONResponse:
    """Return active LLM configuration with API key masked."""
    view = await get_model_integration(request)
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, view.model_dump(mode="json")),
    )


@api_v1_router.put(
    "/integrations/model",
    response_model=ApiResponse[ModelProviderView],
)
async def update_model_integration_v1(
    payload: ModelProviderInput,
    request: Request,
) -> JSONResponse:
    """Update active LLM provider settings at runtime."""
    view = await update_model_integration(payload, request)
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, view.model_dump(mode="json")),
    )


@api_v1_router.post(
    "/integrations/model/test",
    response_model=ApiResponse[ProviderConnectivityResult],
)
async def test_model_integration_v1(request: Request) -> JSONResponse:
    """Test connectivity to the active LLM client."""
    res = await test_model_integration(request)
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, res.model_dump(mode="json")),
    )


# ---------------------------------------------------------------------------
# Public Deployment Events API (SPEC-010 §10.2, OBS-AC-023)
# ---------------------------------------------------------------------------


@api_v1_router.post(
    "/deployments",
    response_model=ApiResponse[DeploymentEvent],
    status_code=status.HTTP_201_CREATED,
)
async def create_deployment_v1(
    payload: CreateDeploymentRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    """Record a deployment event for correlation during investigations."""
    payload_dict = payload.model_dump(mode="json")
    payload_hash, cached = _check_idempotency(
        request, operation="create_deployment", key=idempotency_key, payload=payload_dict
    )
    if cached is not None:
        return cached

    stores = _get_stores(request)
    dep_id = f"dep-{uuid4().hex[:12]}"
    event = DeploymentEvent(
        deployment_id=dep_id,
        service=payload.service,
        version=payload.version,
        environment=payload.environment,
        source=payload.source,
        deployed_at=payload.deployed_at,
        metadata=payload.metadata,
    )
    await stores.deployments.save(event)
    await _audit(
        request,
        AuditActionType.DEPLOYMENT_RECORDED,
        "user",
        "deployment",
        dep_id,
        {"service": payload.service, "version": payload.version},
    )
    body = _envelope(request, event.model_dump(mode="json"))
    _save_idempotency(
        request,
        operation="create_deployment",
        key=idempotency_key,
        payload_hash=payload_hash,
        status_code=status.HTTP_201_CREATED,
        body=body,
    )
    return JSONResponse(status_code=status.HTTP_201_CREATED, content=body)


@api_v1_router.get(
    "/deployments",
    response_model=PaginatedResponse[DeploymentEvent],
)
async def list_deployments_v1(
    request: Request,
    service: str | None = Query(default=None),
    environment: str | None = Query(default=None),
    start_time: Annotated[datetime | None, Query()] = None,
    end_time: Annotated[datetime | None, Query()] = None,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> JSONResponse:
    """List recorded deployment events with optional service, environment, and time filters."""
    stores = _get_stores(request)
    events = await stores.deployments.list_filtered(
        service=service,
        environment=environment,
        start_time=start_time,
        end_time=end_time,
    )
    page, pagination = paginate_items(
        events,
        limit=limit,
        cursor=cursor,
        sort_key=lambda d: (d.deployed_at, d.deployment_id),
        reverse=True,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_paginated_envelope(
            request, [item.model_dump(mode="json") for item in page], pagination
        ),
    )


# ---------------------------------------------------------------------------
# Internal Go-to-Python APIs (SPEC-008 §8.2, protected by X-Internal-Token)
# ---------------------------------------------------------------------------


@internal_v1_router.post(
    "/investigations",
    response_model=ApiResponse[InternalDispatchAccepted],
    status_code=status.HTTP_202_ACCEPTED,
)
async def internal_dispatch_investigation(
    payload: InternalDispatchRequest, request: Request
) -> JSONResponse:
    """Idempotently accept an investigation dispatch from Go Control Plane."""
    runner = _get_runner(request)
    try:
        state, _replayed = await runner.dispatch_investigation(payload)
    except InvestigationConflictError as exc:
        raise ApiError(status.HTTP_409_CONFLICT, "dispatch_conflict", str(exc)) from exc

    accepted = InternalDispatchAccepted(
        investigation_id=state.investigation_id,
        status=state.status,
    )
    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content=_envelope(request, accepted.model_dump(mode="json")),
    )


@internal_v1_router.get(
    "/investigations/{investigation_id}",
    response_model=ApiResponse[InvestigationState],
)
async def internal_get_investigation(investigation_id: str, request: Request) -> JSONResponse:
    """Retrieve AI execution status and summary for Go Control Plane."""
    return await get_investigation_v1(investigation_id, request)


@internal_v1_router.get(
    "/investigations/{investigation_id}/evidence",
    response_model=PaginatedResponse[EvidenceItem],
)
async def internal_list_evidence(
    investigation_id: str,
    request: Request,
    source_type: Annotated[EvidenceSourceType | None, Query()] = None,
    provider: Annotated[ProviderType | None, Query()] = None,
    service: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> JSONResponse:
    """Internal Go-facade endpoint for listing evidence."""
    return await list_investigation_evidence_v1(
        investigation_id,
        request,
        source_type=source_type,
        provider=provider,
        service=service,
        limit=limit,
        cursor=cursor,
    )


@internal_v1_router.get(
    "/investigations/{investigation_id}/hypotheses",
    response_model=PaginatedResponse[Hypothesis],
)
async def internal_list_hypotheses(
    investigation_id: str,
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> JSONResponse:
    """Internal Go-facade endpoint for listing hypotheses."""
    return await list_investigation_hypotheses_v1(
        investigation_id, request, limit=limit, cursor=cursor
    )


@internal_v1_router.get("/investigations/{investigation_id}/report")
async def internal_get_latest_report(
    investigation_id: str,
    request: Request,
    accept: str = Header(default="application/json", alias="Accept"),
) -> Response:
    """Internal Go-facade endpoint for latest RCA report."""
    return await get_latest_report_v1(investigation_id, request, accept=accept)


@internal_v1_router.get(
    "/investigations/{investigation_id}/reports",
    response_model=PaginatedResponse[RCAReport],
)
async def internal_list_reports(
    investigation_id: str,
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
) -> JSONResponse:
    """Internal Go-facade endpoint for listing report versions."""
    return await list_report_versions_v1(investigation_id, request, limit=limit, cursor=cursor)


@internal_v1_router.get(
    "/investigations/{investigation_id}/reports/{report_id}",
    response_model=ApiResponse[RCAReport],
)
async def internal_get_report_version(
    investigation_id: str, report_id: str, request: Request
) -> JSONResponse:
    """Internal Go-facade endpoint for retrieving a specific report version."""
    return await get_report_version_v1(investigation_id, report_id, request)


@internal_v1_router.get(
    "/investigations/{investigation_id}/events",
    response_model=ApiResponse[list[SSEEventEnvelope]],
)
async def internal_replay_events(
    investigation_id: str,
    request: Request,
    since_seq: int = Query(default=0, ge=0),
) -> JSONResponse:
    """Internal SSE event replay endpoint for Go Last-Event-ID reconnects (SPEC-008 §8.2)."""
    runner = _get_runner(request)
    correlation_id = build_api_meta(request).correlation_id
    try:
        await runner.get_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise ApiError(status.HTTP_404_NOT_FOUND, "not_found", str(exc)) from exc

    events = runner.get_events_since(investigation_id, since_seq)
    envelopes = [
        SSEEventEnvelope(
            investigation_id=ev.investigation_id,
            correlation_id=correlation_id,
            sequence_id=ev.sequence_id,
            timestamp=ev.timestamp,
            type=ev.event_type,
            data={"status": ev.status.value, "step": ev.step, "message": ev.message},
        ).model_dump(mode="json")
        for ev in events
    ]
    return JSONResponse(status_code=status.HTTP_200_OK, content=_envelope(request, envelopes))


@internal_v1_router.post(
    "/investigations/{investigation_id}/resume",
    response_model=ApiResponse[InvestigationState],
    status_code=status.HTTP_202_ACCEPTED,
)
async def internal_resume_investigation(
    investigation_id: str,
    request: Request,
    payload: ResumeInvestigationRequest | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    """Internal resume endpoint called by Go Control Plane."""
    return await resume_investigation_v1(
        investigation_id, request, payload=payload, idempotency_key=idempotency_key
    )


@internal_v1_router.post(
    "/investigations/{investigation_id}/cancel",
    response_model=ApiResponse[InvestigationState],
)
async def internal_cancel_investigation(
    investigation_id: str,
    request: Request,
    payload: CancelInvestigationRequest | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    """Internal cancel endpoint called by Go Control Plane."""
    return await cancel_investigation_v1(
        investigation_id, request, payload=payload, idempotency_key=idempotency_key
    )


@internal_v1_router.post(
    "/investigations/{investigation_id}/review",
    response_model=ApiResponse[InvestigationState],
)
async def internal_submit_review(
    investigation_id: str,
    feedback: HumanReviewFeedback,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    """Internal review endpoint called by Go Control Plane."""
    return await submit_review_v1(
        investigation_id, feedback, request, idempotency_key=idempotency_key
    )


@internal_v1_router.post(
    "/investigations/{investigation_id}/feedback",
    response_model=ApiResponse[InvestigationFeedbackRecord],
    status_code=status.HTTP_201_CREATED,
)
async def internal_submit_feedback(
    investigation_id: str,
    payload: InvestigationFeedbackRequest,
    request: Request,
) -> JSONResponse:
    """Internal feedback endpoint called by Go Control Plane."""
    return await submit_feedback_v1(investigation_id, payload, request)
