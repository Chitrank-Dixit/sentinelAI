"""HTTP REST and Server-Sent Events endpoints for SentinelAI (SPEC-002)."""

import asyncio
import hmac
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import PlainTextResponse, StreamingResponse

from src.engine.guardrails import InvalidTransitionError, validate_incident_transition
from src.engine.runner import (
    InvestigationConflictError,
    InvestigationNotFoundError,
    InvestigationRunner,
)
from src.eval.runner import evaluate_scenario
from src.eval.scenarios import get_builtin_scenarios
from src.providers.registry import ProviderRegistry
from src.schemas.audit import AuditActionType, AuditEvent
from src.schemas.evaluation import EvaluationResult, RunEvaluationRequest
from src.schemas.evidence import EvidenceItem, EvidenceSourceType, ProviderType
from src.schemas.incident import (
    CreateIncidentRequest,
    CreateInvestigationRequest,
    HumanReviewFeedback,
    Incident,
    IncidentFilterParams,
    IncidentSeverity,
    IncidentStatus,
    IncidentTransitionRequest,
    UpdateIncidentRequest,
)
from src.schemas.integrations import (
    DependencyHealth,
    ModelProviderInput,
    ModelProviderView,
    ObservabilityProviderInput,
    ObservabilityProviderView,
    ProviderConnectivityResult,
    SystemHealthResponse,
)
from src.schemas.investigation import (
    InvestigationEvent,
    InvestigationState,
    InvestigationStatus,
    RCAReport,
)
from src.schemas.service import (
    CreateServiceRequest,
    ServiceRecord,
    UpdateServiceRequest,
)


async def verify_internal_token(
    request: Request,
    x_internal_token: str | None = Header(default=None, alias="X-Internal-Token"),
) -> None:
    """Enforce X-Internal-Token on /v1/* and /internal/v1/* routes (fail closed in non-dev)."""
    cfg = request.app.state.config
    if cfg.internal_token is None:
        if cfg.app_env.lower() == "development":
            return
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Internal service authentication is required",
        )
    expected = cfg.internal_token.get_secret_value()
    if not x_internal_token or not hmac.compare_digest(x_internal_token, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Internal-Token",
        )


router = APIRouter()
v1_router = APIRouter(dependencies=[Depends(verify_internal_token)])


def _get_runner(request: Request) -> InvestigationRunner:
    return request.app.state.runner


def _get_stores(request: Request):  # type: ignore[no-untyped-def]
    return request.app.state.stores


def _get_providers(request: Request) -> ProviderRegistry:
    return request.app.state.providers


async def _audit(
    request: Request,
    action: AuditActionType,
    actor: str,
    resource_type: str,
    resource_id: str,
    details: dict[str, str] | None = None,
) -> None:
    stores = _get_stores(request)
    await stores.audit.append(
        AuditEvent(
            audit_id=f"aud-{uuid4().hex[:12]}",
            action=action,
            actor=actor,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
        )
    )


# ---------------------------------------------------------------------------
# Health & Metrics
# ---------------------------------------------------------------------------


@router.get("/health", response_model=SystemHealthResponse)
async def health(request: Request, response: Response) -> SystemHealthResponse:
    """System health check with version, build ID, and dependency checks (FR-002)."""
    cfg = request.app.state.config
    stores = _get_stores(request)
    db_ok, db_detail = await stores.health_check()
    deps = [
        DependencyHealth(
            name="database",
            status="healthy" if db_ok else "unhealthy",
            detail=db_detail,
        )
    ]
    overall = "ok" if db_ok else "degraded"
    if not db_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return SystemHealthResponse(
        status=overall,
        version=cfg.version,
        build_id=cfg.build_id,
        dependencies=deps,
    )


@router.get("/metrics")
async def metrics(request: Request) -> dict[str, int]:
    """Basic operational counters for SentinelAI (OPS-003)."""
    stores = _get_stores(request)
    investigations = await stores.investigations.list_all()
    incidents = await stores.incidents.list_filtered()
    return {
        "incidents_total": len(incidents),
        "investigations_total": len(investigations),
        "investigations_running": sum(
            1 for i in investigations if i.status == InvestigationStatus.RUNNING
        ),
        "investigations_completed": sum(
            1 for i in investigations if i.status == InvestigationStatus.COMPLETED
        ),
    }


# ---------------------------------------------------------------------------
# Incident Management
# ---------------------------------------------------------------------------


async def _validate_no_deactivated_services(stores, service_refs: list[str]) -> None:  # type: ignore[no-untyped-def]
    """Reject associating an incident with a registered-and-deactivated service (UC-004)."""
    for ref in service_refs:
        svc = await stores.services.get(ref) or await stores.services.get_by_name(ref)
        if svc is not None and not svc.active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Service '{ref}' is deactivated and cannot be associated with new incidents",
            )


@v1_router.post("/v1/incidents", response_model=Incident, status_code=status.HTTP_201_CREATED)
async def create_incident(payload: CreateIncidentRequest, request: Request) -> Incident:
    """Create a standalone incident (FR-010)."""
    stores = _get_stores(request)
    await _validate_no_deactivated_services(stores, payload.affected_services)
    inc_id = payload.incident_id or f"inc-{uuid4().hex[:12]}"
    existing = await stores.incidents.get(inc_id)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Incident '{inc_id}' already exists",
        )
    incident = Incident(
        incident_id=inc_id,
        title=payload.title,
        description=payload.description,
        severity=payload.severity,
        status=IncidentStatus.OPEN,
        time_window=payload.time_window,
        affected_services=payload.affected_services,
        tags=payload.tags,
        metadata=payload.metadata,
    )
    try:
        await stores.incidents.save(incident)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Persistence error: {exc}",
        ) from exc
    await _audit(request, AuditActionType.INCIDENT_CREATED, "user", "incident", inc_id)
    return incident


@v1_router.get("/v1/incidents", response_model=list[Incident])
async def list_incidents(
    request: Request,
    incident_status: Annotated[IncidentStatus | None, Query(alias="status")] = None,
    severity: Annotated[IncidentSeverity | None, Query()] = None,
    service: str | None = Query(default=None),
) -> list[Incident]:
    """List incidents with optional status, severity, and service filters."""
    stores = _get_stores(request)
    filters = IncidentFilterParams(status=incident_status, severity=severity, service=service)
    return await stores.incidents.list_filtered(filters)


@v1_router.get("/v1/incidents/{incident_id}", response_model=Incident)
async def get_incident(incident_id: str, request: Request) -> Incident:
    """Get a single incident by ID."""
    stores = _get_stores(request)
    incident = await stores.incidents.get(incident_id)
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident '{incident_id}' not found",
        )
    return incident


@v1_router.patch("/v1/incidents/{incident_id}", response_model=Incident)
async def update_incident(
    incident_id: str, payload: UpdateIncidentRequest, request: Request
) -> Incident:
    """Update incident metadata."""
    stores = _get_stores(request)
    existing = await stores.incidents.get(incident_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident '{incident_id}' not found",
        )
    if payload.affected_services is not None:
        await _validate_no_deactivated_services(stores, payload.affected_services)
    updates = payload.model_dump(exclude_none=True)
    updates["updated_at"] = datetime.now(UTC)
    updated = existing.model_copy(update=updates)
    await stores.incidents.save(updated)
    await _audit(request, AuditActionType.INCIDENT_UPDATED, "user", "incident", incident_id)
    return updated


@v1_router.post("/v1/incidents/{incident_id}/transition", response_model=Incident)
async def transition_incident(
    incident_id: str, payload: IncidentTransitionRequest, request: Request
) -> Incident:
    """Transition incident lifecycle status with audit logging (FR-021)."""
    stores = _get_stores(request)
    existing = await stores.incidents.get(incident_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident '{incident_id}' not found",
        )
    try:
        validate_incident_transition(existing.status, payload.target_status)
    except InvalidTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    updated = existing.model_copy(
        update={"status": payload.target_status, "updated_at": datetime.now(UTC)}
    )
    await stores.incidents.save(updated)
    await _audit(
        request,
        AuditActionType.INCIDENT_TRANSITIONED,
        payload.actor,
        "incident",
        incident_id,
        {
            "from": existing.status.value,
            "to": payload.target_status.value,
            "reason": payload.reason,
        },
    )
    return updated


@v1_router.get(
    "/v1/incidents/{incident_id}/investigations", response_model=list[InvestigationState]
)
async def list_incident_investigations(
    incident_id: str, request: Request
) -> list[InvestigationState]:
    """List all investigations linked to an incident (FR-015)."""
    stores = _get_stores(request)
    return await stores.investigations.list_by_incident(incident_id)


# ---------------------------------------------------------------------------
# Service Registry
# ---------------------------------------------------------------------------


@v1_router.post("/v1/services", response_model=ServiceRecord, status_code=status.HTTP_201_CREATED)
async def register_service(payload: CreateServiceRequest, request: Request) -> ServiceRecord:
    """Register a service with telemetry identifiers (FR-030)."""
    stores = _get_stores(request)
    svc_id = payload.service_id or f"svc-{uuid4().hex[:12]}"
    if await stores.services.get(svc_id) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=f"Service '{svc_id}' already exists"
        )
    if await stores.services.get_by_name(payload.name) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Service name '{payload.name}' already registered",
        )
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
    return record


@v1_router.get("/v1/services", response_model=list[ServiceRecord])
async def list_services(
    request: Request, active_only: bool = Query(default=False)
) -> list[ServiceRecord]:
    """List registered services."""
    stores = _get_stores(request)
    return await stores.services.list_all(active_only=active_only)


@v1_router.get("/v1/services/{service_id}", response_model=ServiceRecord)
async def get_service(service_id: str, request: Request) -> ServiceRecord:
    """Get a registered service by ID."""
    stores = _get_stores(request)
    svc = await stores.services.get(service_id)
    if svc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Service '{service_id}' not found"
        )
    return svc


@v1_router.patch("/v1/services/{service_id}", response_model=ServiceRecord)
async def update_service(
    service_id: str, payload: UpdateServiceRequest, request: Request
) -> ServiceRecord:
    """Update a registered service."""
    stores = _get_stores(request)
    existing = await stores.services.get(service_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Service '{service_id}' not found"
        )
    updates = payload.model_dump(exclude_none=True)
    updates["updated_at"] = datetime.now(UTC)
    updated = existing.model_copy(update=updates)
    await stores.services.save(updated)
    await _audit(request, AuditActionType.SERVICE_MODIFIED, "user", "service", service_id)
    return updated


@v1_router.post("/v1/services/{service_id}/deactivate", response_model=ServiceRecord)
async def deactivate_service(service_id: str, request: Request) -> ServiceRecord:
    """Deactivate a registered service (FR-036)."""
    stores = _get_stores(request)
    existing = await stores.services.get(service_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Service '{service_id}' not found"
        )
    updated = existing.model_copy(update={"active": False, "updated_at": datetime.now(UTC)})
    await stores.services.save(updated)
    await _audit(
        request,
        AuditActionType.SERVICE_MODIFIED,
        "user",
        "service",
        service_id,
        {"active": "false"},
    )
    return updated


@v1_router.post("/v1/services/{service_id}/activate", response_model=ServiceRecord)
async def activate_service(service_id: str, request: Request) -> ServiceRecord:
    """Reactivate a registered service (UC-004, FR-037)."""
    stores = _get_stores(request)
    existing = await stores.services.get(service_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Service '{service_id}' not found"
        )
    updated = existing.model_copy(update={"active": True, "updated_at": datetime.now(UTC)})
    await stores.services.save(updated)
    await _audit(
        request,
        AuditActionType.SERVICE_MODIFIED,
        "user",
        "service",
        service_id,
        {"active": "true"},
    )
    return updated


# ---------------------------------------------------------------------------
# Investigations, Evidence Explorer, Reports & SSE
# ---------------------------------------------------------------------------


@v1_router.post(
    "/v1/investigations",
    response_model=InvestigationState,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_investigation(
    payload: CreateInvestigationRequest,
    request: Request,
) -> InvestigationState:
    """Create and asynchronously start a new incident investigation."""
    runner = _get_runner(request)
    try:
        return await runner.start_investigation(payload)
    except InvestigationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvestigationConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@v1_router.get("/v1/investigations/{investigation_id}", response_model=InvestigationState)
async def get_investigation(investigation_id: str, request: Request) -> InvestigationState:
    """Retrieve the current state and RCA report of an investigation."""
    runner = _get_runner(request)
    try:
        return await runner.get_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@v1_router.get("/v1/investigations/{investigation_id}/evidence", response_model=list[EvidenceItem])
async def get_investigation_evidence(
    investigation_id: str,
    request: Request,
    source_type: Annotated[EvidenceSourceType | None, Query()] = None,
    service: str | None = Query(default=None),
    provider: Annotated[ProviderType | None, Query()] = None,
) -> list[EvidenceItem]:
    """Filterable Evidence Explorer endpoint (FR-080)."""
    runner = _get_runner(request)
    try:
        state = await runner.get_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    items = state.evidence
    if source_type is not None:
        items = [i for i in items if i.source_type == source_type]
    if service is not None:
        items = [i for i in items if i.service == service]
    if provider is not None:
        items = [i for i in items if i.provenance.provider == provider]
    return items


@v1_router.get("/v1/investigations/{investigation_id}/report", response_model=RCAReport)
async def get_investigation_report(
    investigation_id: str,
    request: Request,
    export_format: str = Query(default="json", alias="format"),
) -> RCAReport | PlainTextResponse:
    """Retrieve the RCA report in JSON or Markdown format (FR-163)."""
    runner = _get_runner(request)
    try:
        state = await runner.get_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if state.report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="RCA report has not been generated yet",
        )
    if export_format.lower() in {"md", "markdown"}:
        return PlainTextResponse(state.report.to_markdown(), media_type="text/markdown")
    return state.report


@v1_router.post("/v1/investigations/{investigation_id}/cancel", response_model=InvestigationState)
async def cancel_investigation(investigation_id: str, request: Request) -> InvestigationState:
    """Cancel an active investigation."""
    runner = _get_runner(request)
    try:
        return await runner.cancel_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvestigationConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@v1_router.post(
    "/v1/investigations/{investigation_id}/resume",
    response_model=InvestigationState,
    status_code=status.HTTP_202_ACCEPTED,
)
async def resume_investigation(investigation_id: str, request: Request) -> InvestigationState:
    """Resume an interrupted or cancelled investigation from its last checkpoint."""
    runner = _get_runner(request)
    try:
        return await runner.resume_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvestigationConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@v1_router.post("/v1/investigations/{investigation_id}/review", response_model=InvestigationState)
async def review_investigation(
    investigation_id: str,
    feedback: HumanReviewFeedback,
    request: Request,
) -> InvestigationState:
    """Submit human review feedback bound to report_version."""
    runner = _get_runner(request)
    try:
        return await runner.submit_review(investigation_id, feedback)
    except InvestigationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvestigationConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@v1_router.get("/v1/investigations/{investigation_id}/events")
async def stream_investigation_events(
    investigation_id: str,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
) -> StreamingResponse:
    """Stream real-time investigation progress events via SSE with Last-Event-ID replay."""
    runner = _get_runner(request)
    try:
        current = await runner.get_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    queue = runner.subscribe(investigation_id)
    replay_since: int | None = None
    if last_event_id is not None:
        try:
            replay_since = int(last_event_id)
        except ValueError:
            replay_since = None

    async def event_stream() -> AsyncIterator[str]:
        try:
            if replay_since is not None:
                for missed in runner.get_events_since(investigation_id, replay_since):
                    yield (
                        f"id: {missed.sequence_id}\n"
                        f"event: {missed.event_type.value}\n"
                        f"data: {missed.model_dump_json()}\n\n"
                    )
            else:
                yield f"event: snapshot\ndata: {current.model_dump_json()}\n\n"

            if current.status in {
                InvestigationStatus.COMPLETED,
                InvestigationStatus.INCONCLUSIVE,
                InvestigationStatus.CANCELLED,
                InvestigationStatus.FAILED,
            }:
                return

            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield (
                        f"id: {ev.sequence_id}\n"
                        f"event: {ev.event_type.value}\n"
                        f"data: {ev.model_dump_json()}\n\n"
                    )
                    if ev.status in {
                        InvestigationStatus.COMPLETED,
                        InvestigationStatus.INCONCLUSIVE,
                        InvestigationStatus.CANCELLED,
                        InvestigationStatus.FAILED,
                    }:
                        break
                except TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            runner.unsubscribe(investigation_id, queue)

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@v1_router.get(
    "/v1/investigations/{investigation_id}/events/replay",
    response_model=list[InvestigationEvent],
)
async def replay_investigation_events(
    investigation_id: str,
    request: Request,
    since_seq: int = Query(default=0, ge=0),
) -> list[InvestigationEvent]:
    """Return buffered investigation events with sequence_id > since_seq (ADR-003)."""
    runner = _get_runner(request)
    try:
        await runner.get_investigation(investigation_id)
    except InvestigationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return runner.get_events_since(investigation_id, since_seq)


# ---------------------------------------------------------------------------
# Integrations & Audit Log
# ---------------------------------------------------------------------------


@v1_router.get("/v1/integrations/observability", response_model=list[ObservabilityProviderView])
async def list_observability_integrations(request: Request) -> list[ObservabilityProviderView]:
    """List observability provider configurations with secrets masked (SR-002)."""
    return _get_providers(request).list_views()


@v1_router.put(
    "/v1/integrations/observability/{provider}",
    response_model=ObservabilityProviderView,
)
async def update_observability_integration(
    provider: ProviderType,
    payload: ObservabilityProviderInput,
    request: Request,
) -> ObservabilityProviderView:
    """Configure an observability provider at runtime."""
    stores = _get_stores(request)
    view = _get_providers(request).configure_provider(provider, payload)
    await stores.integrations.save_observability(provider, payload)
    await _audit(
        request,
        AuditActionType.INTEGRATION_UPDATED,
        "user",
        "observability_provider",
        provider.value,
    )
    return view


@v1_router.post(
    "/v1/integrations/observability/{provider}/test",
    response_model=ProviderConnectivityResult,
)
async def test_observability_integration(
    provider: ProviderType,
    request: Request,
) -> ProviderConnectivityResult:
    """Test connectivity to a configured observability provider."""
    return await _get_providers(request).test_connectivity(provider)


@v1_router.get("/v1/integrations/model", response_model=ModelProviderView)
async def get_model_integration(request: Request) -> ModelProviderView:
    """Return active LLM configuration with API key masked (SR-002)."""
    cfg = request.app.state.model_config_view
    return cfg


@v1_router.put("/v1/integrations/model", response_model=ModelProviderView)
async def update_model_integration(
    payload: ModelProviderInput, request: Request
) -> ModelProviderView:
    """Update active LLM provider settings at runtime."""
    stores = _get_stores(request)
    await stores.integrations.save_model(payload)
    view = ModelProviderView(
        provider=payload.provider,
        model_name=payload.model_name,
        base_url=payload.base_url,
        has_api_key=payload.api_key is not None,
        temperature=payload.temperature,
        max_tokens=payload.max_tokens,
    )
    request.app.state.model_config_view = view
    await _audit(
        request,
        AuditActionType.INTEGRATION_UPDATED,
        "user",
        "model_provider",
        payload.model_name,
    )
    return view


@v1_router.post("/v1/integrations/model/test", response_model=ProviderConnectivityResult)
async def test_model_integration(request: Request) -> ProviderConnectivityResult:
    """Test connectivity to the active LLM client."""
    model = request.app.state.model_client
    ok, msg = await model.health_check()
    return ProviderConnectivityResult(
        target=request.app.state.model_config_view.model_name,
        healthy=ok,
        message=msg,
    )


@v1_router.get("/v1/audit-events", response_model=list[AuditEvent])
async def list_audit_events(
    request: Request, limit: int = Query(default=100, ge=1, le=500)
) -> list[AuditEvent]:
    """List recent audit events."""
    stores = _get_stores(request)
    return await stores.audit.list_recent(limit=limit)


@v1_router.post("/v1/evaluations/run", response_model=list[EvaluationResult])
async def run_evaluations(
    request: Request,
    payload: RunEvaluationRequest | None = None,
) -> list[EvaluationResult]:
    """Execute built-in synthetic evaluation scenarios and persist results (UC-017)."""
    stores = _get_stores(request)
    scenarios = get_builtin_scenarios()
    if payload is not None and payload.scenario_id is not None:
        scenarios = [s for s in scenarios if s.scenario_id == payload.scenario_id]
        if not scenarios:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Evaluation scenario '{payload.scenario_id}' not found",
            )

    results: list[EvaluationResult] = []
    for scenario in scenarios:
        res = await evaluate_scenario(scenario, store=stores.evaluations)
        results.append(res)

    await _audit(
        request,
        AuditActionType.EVALUATION_RUN,
        "admin",
        "evaluation",
        payload.scenario_id if payload and payload.scenario_id else "all",
        {"count": str(len(results))},
    )
    return results


@v1_router.get("/v1/evaluations", response_model=list[EvaluationResult])
async def list_evaluations(
    request: Request,
    scenario_id: str | None = Query(default=None),
) -> list[EvaluationResult]:
    """List persisted synthetic evaluation results."""
    stores = _get_stores(request)
    return await stores.evaluations.list_results(scenario_id=scenario_id)


router.include_router(v1_router)
