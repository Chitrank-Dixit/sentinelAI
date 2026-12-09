"""Async investigation lifecycle manager with SSE replay, audit logging, and startup recovery."""

import asyncio
import contextlib
import time
from collections import deque
from datetime import UTC, datetime
from uuid import uuid4

from opentelemetry import context as otel_context
from opentelemetry.trace import Status, StatusCode

from src.config import ExecutionLimits
from src.engine.graph import build_investigation_graph
from src.engine.guardrails import (
    ExecutionBudgetTracker,
    InvalidTransitionError,
    InvestigationCancelledError,
    validate_incident_transition,
    validate_investigation_transition,
)
from src.llm.client import ModelClient
from src.logging_config import reset_log_context, set_log_context
from src.persistence.protocols import (
    AuditStore,
    IncidentStore,
    InvestigationStore,
    ServiceStore,
)
from src.providers.registry import ProviderRegistry
from src.schemas.api import InternalDispatchRequest, InvestigationFeedbackRecord
from src.schemas.audit import AuditActionType, AuditEvent
from src.schemas.incident import (
    CreateInvestigationRequest,
    HumanReviewFeedback,
    IncidentContext,
    IncidentStatus,
    ReviewDecision,
)
from src.schemas.investigation import (
    InvestigationEvent,
    InvestigationEventType,
    InvestigationState,
    InvestigationStatus,
)
from src.schemas.ops import RecoveryReport, StartupRecoveryMode
from src.telemetry import get_telemetry


class InvestigationNotFoundError(KeyError):
    """Raised when an investigation ID does not exist in the state store."""


class InvestigationConflictError(ValueError):
    """Raised when an operation is invalid for the current investigation status."""


class InvestigationRunner:
    """Coordinates background investigation tasks, checkpoints, SSE replay, and recovery."""

    def __init__(
        self,
        store: InvestigationStore,
        providers: ProviderRegistry,
        model: ModelClient,
        limits: ExecutionLimits,
        event_queue_maxsize: int = 128,
        event_history_maxsize: int = 256,
        incident_store: IncidentStore | None = None,
        service_store: ServiceStore | None = None,
        audit_store: AuditStore | None = None,
        config_fingerprint: str | None = None,
    ) -> None:
        self._store = store
        self._providers = providers
        self._model = model
        self._limits = limits
        self._event_queue_maxsize = event_queue_maxsize
        self._event_history_maxsize = event_history_maxsize
        self._incident_store = incident_store
        self._service_store = service_store
        self._audit_store = audit_store
        self._config_fingerprint = config_fingerprint
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._subscribers: dict[str, list[asyncio.Queue[InvestigationEvent]]] = {}
        self._event_history: dict[str, deque[InvestigationEvent]] = {}
        self._sequence_counters: dict[str, int] = {}
        self._dispatch_hashes: dict[str, str] = {}
        self._feedback: dict[str, list[InvestigationFeedbackRecord]] = {}

    def subscribe(self, investigation_id: str) -> asyncio.Queue[InvestigationEvent]:
        """Register a bounded event queue for SSE streaming."""
        queue: asyncio.Queue[InvestigationEvent] = asyncio.Queue(maxsize=self._event_queue_maxsize)
        self._subscribers.setdefault(investigation_id, []).append(queue)
        return queue

    def unsubscribe(self, investigation_id: str, queue: asyncio.Queue[InvestigationEvent]) -> None:
        """Remove an SSE subscriber queue."""
        queues = self._subscribers.get(investigation_id)
        if queues and queue in queues:
            queues.remove(queue)

    def get_events_since(
        self, investigation_id: str, last_sequence_id: int
    ) -> list[InvestigationEvent]:
        """Return buffered events with sequence_id > last_sequence_id for SSE replay."""
        history = self._event_history.get(investigation_id)
        if not history:
            return []
        return [ev for ev in history if ev.sequence_id > last_sequence_id]

    def check_event_retention(
        self, investigation_id: str, last_sequence_id: int
    ) -> tuple[list[InvestigationEvent], bool, int]:
        """Return (replayed_events, retention_gap_detected, latest_sequence_id)."""
        history = self._event_history.get(investigation_id)
        latest_seq = self._sequence_counters.get(investigation_id, 0)
        if not history:
            gap = last_sequence_id > 0 and latest_seq > 0 and last_sequence_id < latest_seq
            return [], gap, latest_seq
        earliest_seq = history[0].sequence_id
        if last_sequence_id > 0 and earliest_seq > 1 and last_sequence_id < earliest_seq - 1:
            return [], True, history[-1].sequence_id
        return (
            [ev for ev in history if ev.sequence_id > last_sequence_id],
            False,
            history[-1].sequence_id,
        )

    def _emit_event(
        self,
        investigation_id: str,
        event_type: InvestigationEventType,
        status: InvestigationStatus,
        step: str,
        message: str = "",
    ) -> None:
        seq = self._sequence_counters.get(investigation_id, 0) + 1
        self._sequence_counters[investigation_id] = seq
        event = InvestigationEvent(
            sequence_id=seq,
            investigation_id=investigation_id,
            event_type=event_type,
            status=status,
            step=step,
            message=message,
        )
        history = self._event_history.setdefault(
            investigation_id, deque(maxlen=self._event_history_maxsize)
        )
        history.append(event)

        for queue in self._subscribers.get(investigation_id, []):
            if queue.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(event)

    async def _record_audit(
        self,
        action: AuditActionType,
        actor: str,
        resource_type: str,
        resource_id: str,
        details: dict[str, str] | None = None,
    ) -> None:
        if self._audit_store is not None:
            await self._audit_store.append(
                AuditEvent(
                    audit_id=f"aud-{uuid4().hex[:12]}",
                    action=action,
                    actor=actor,
                    resource_type=resource_type,
                    resource_id=resource_id,
                    details=details or {},
                )
            )

    async def _resolve_incident_context(
        self, request: CreateInvestigationRequest
    ) -> IncidentContext:
        if request.incident is not None:
            return request.incident
        assert request.incident_id is not None
        if self._incident_store is None:
            raise InvestigationNotFoundError(
                f"Incident '{request.incident_id}' cannot be resolved without IncidentStore"
            )
        incident = await self._incident_store.get(request.incident_id)
        if incident is None:
            raise InvestigationNotFoundError(f"Incident '{request.incident_id}' not found")
        if incident.status == IncidentStatus.OPEN:
            validate_incident_transition(incident.status, IncidentStatus.INVESTIGATING)
            updated = incident.model_copy(
                update={
                    "status": IncidentStatus.INVESTIGATING,
                    "updated_at": datetime.now(UTC),
                }
            )
            await self._incident_store.save(updated)
        return IncidentContext.from_incident(incident)

    async def start_investigation(
        self,
        request: CreateInvestigationRequest,
    ) -> InvestigationState:
        """Create and launch a new background investigation."""
        inv_id = request.investigation_id or f"inv-{uuid4().hex[:12]}"
        existing = await self._store.get(inv_id)
        if existing is not None:
            raise InvestigationConflictError(f"Investigation '{inv_id}' already exists")

        incident_ctx = await self._resolve_incident_context(request)
        state = InvestigationState(
            investigation_id=inv_id,
            incident=incident_ctx,
            status=InvestigationStatus.PENDING,
            current_step="initialized",
            config_fingerprint=self._config_fingerprint,
        )
        await self._store.save(state)
        self._emit_event(
            inv_id,
            InvestigationEventType.INVESTIGATION_CREATED,
            state.status,
            state.current_step,
            "Investigation queued",
        )
        await self._record_audit(
            AuditActionType.INVESTIGATION_STARTED,
            actor="system",
            resource_type="investigation",
            resource_id=inv_id,
            details={"incident_id": incident_ctx.incident_id},
        )
        self._launch_task(state)
        return state

    async def dispatch_investigation(
        self,
        request: InternalDispatchRequest,
    ) -> tuple[InvestigationState, bool]:
        """Idempotently dispatch an investigation from Go Control Plane (SPEC-008 §8.3)."""
        from src.api.idempotency import compute_payload_hash

        payload_hash = compute_payload_hash(
            request.model_dump(mode="json", exclude={"correlation_id", "idempotency_key"})
        )
        existing = await self._store.get(request.investigation_id)
        if existing is not None:
            prior_hash = self._dispatch_hashes.get(request.investigation_id)
            if prior_hash is not None and prior_hash == payload_hash:
                return existing, True
            raise InvestigationConflictError(
                f"Conflicting dispatch payload for investigation '{request.investigation_id}'"
            )

        self._dispatch_hashes[request.investigation_id] = payload_hash
        state = await self.start_investigation(
            CreateInvestigationRequest(
                incident=request.incident,
                investigation_id=request.investigation_id,
            )
        )
        return state, False

    async def submit_feedback(
        self,
        investigation_id: str,
        feedback: InvestigationFeedbackRecord,
    ) -> InvestigationFeedbackRecord:
        """Record non-mutating evaluation feedback bound to an RCA report version."""
        state = await self.get_investigation(investigation_id)
        all_reports = list(state.report_versions)
        if state.report is not None and all(
            r.report_id != state.report.report_id for r in all_reports
        ):
            all_reports.append(state.report)
        if not any(
            r.report_id == feedback.report_id and r.version == feedback.report_version
            for r in all_reports
        ):
            raise InvestigationNotFoundError(
                f"Report '{feedback.report_id}' v{feedback.report_version} not found "
                f"for investigation '{investigation_id}'"
            )
        self._feedback.setdefault(investigation_id, []).append(feedback)
        await self._record_audit(
            AuditActionType.REVIEW_SUBMITTED,
            actor="reviewer",
            resource_type="feedback",
            resource_id=feedback.feedback_id,
            details={
                "investigation_id": investigation_id,
                "report_id": feedback.report_id,
                "report_version": str(feedback.report_version),
                "category": feedback.category,
                "rating": feedback.rating,
            },
        )
        return feedback

    def list_feedback(self, investigation_id: str) -> list[InvestigationFeedbackRecord]:
        """Return recorded feedback items for an investigation."""
        return list(self._feedback.get(investigation_id, []))

    async def get_investigation(self, investigation_id: str) -> InvestigationState:
        """Retrieve current investigation state or raise InvestigationNotFoundError."""
        state = await self._store.get(investigation_id)
        if state is None:
            raise InvestigationNotFoundError(f"Investigation '{investigation_id}' not found")
        return state

    async def cancel_investigation(self, investigation_id: str) -> InvestigationState:
        """Cooperatively cancel a running, queued, or pending investigation (idempotent on CANCELLED)."""
        state = await self.get_investigation(investigation_id)
        if state.status == InvestigationStatus.CANCELLED:
            return state
        try:
            validate_investigation_transition(state.status, InvestigationStatus.CANCELLED)
        except InvalidTransitionError as exc:
            raise InvestigationConflictError(str(exc)) from exc

        cancel_event = self._cancel_events.get(investigation_id)
        if cancel_event is not None:
            cancel_event.set()

        task = self._tasks.get(investigation_id)
        if task is not None and not task.done():
            await asyncio.gather(task, return_exceptions=True)

        latest = await self.get_investigation(investigation_id)
        if latest.status != InvestigationStatus.CANCELLED:
            now = datetime.now(UTC)
            latest = latest.model_copy(
                update={
                    "status": InvestigationStatus.CANCELLED,
                    "current_step": "cancelled",
                    "completed_at": now,
                    "updated_at": now,
                }
            )
            await self._store.save(latest)
            self._emit_event(
                investigation_id,
                InvestigationEventType.INVESTIGATION_CANCELLED,
                latest.status,
                latest.current_step,
                "Cancelled",
            )
        await self._record_audit(
            AuditActionType.INVESTIGATION_CANCELLED,
            actor="user",
            resource_type="investigation",
            resource_id=investigation_id,
        )
        return latest

    async def resume_investigation(self, investigation_id: str) -> InvestigationState:
        """Resume a paused, cancelled, or failed investigation from its last checkpoint."""
        state = await self.get_investigation(investigation_id)
        if state.status not in {
            InvestigationStatus.PAUSED,
            InvestigationStatus.CANCELLED,
            InvestigationStatus.FAILED,
        }:
            raise InvestigationConflictError(
                f"Cannot resume investigation in status '{state.status}'"
            )

        resumed = state.model_copy(
            update={
                "status": InvestigationStatus.RUNNING,
                "failure_reason": None,
                "completed_at": None,
                "updated_at": datetime.now(UTC),
            }
        )
        await self._store.save(resumed)
        self._emit_event(
            investigation_id,
            InvestigationEventType.INVESTIGATION_RESUMED,
            resumed.status,
            resumed.current_step,
            "Resuming from checkpoint",
        )
        await self._record_audit(
            AuditActionType.INVESTIGATION_RESUMED,
            actor="user",
            resource_type="investigation",
            resource_id=investigation_id,
        )
        self._launch_task(resumed)
        return resumed

    async def submit_review(
        self,
        investigation_id: str,
        review: HumanReviewFeedback,
    ) -> InvestigationState:
        """Attach human review feedback bound to report_version and optionally re-investigate."""
        state = await self.get_investigation(investigation_id)
        if state.status not in {
            InvestigationStatus.COMPLETED,
            InvestigationStatus.WAITING_FOR_REVIEW,
            InvestigationStatus.INCONCLUSIVE,
        }:
            raise InvestigationConflictError(
                f"Cannot review investigation in status '{state.status}'"
            )
        if state.report is not None and review.report_version != state.report.version:
            raise InvestigationConflictError(
                f"Review targets report_version={review.report_version}, "
                f"but current report is v{state.report.version}"
            )

        for existing_review in state.reviews:
            if (
                review.idempotency_key is not None
                and existing_review.idempotency_key == review.idempotency_key
            ):
                if (
                    existing_review.report_version != review.report_version
                    or existing_review.reviewer != review.reviewer
                    or existing_review.decision != review.decision
                    or existing_review.comment != review.comment
                ):
                    raise InvestigationConflictError(
                        f"Idempotency key '{review.idempotency_key}' already used with a "
                        "different review payload"
                    )
                return state
            if (
                existing_review.report_version == review.report_version
                and existing_review.reviewer == review.reviewer
                and existing_review.decision == review.decision
            ):
                return state

        if (
            review.decision == ReviewDecision.NEEDS_MORE_INVESTIGATION
            and state.review_cycles_used >= self._limits.max_review_cycles
        ):
            raise InvestigationConflictError(
                f"Maximum review cycles ({self._limits.max_review_cycles}) reached "
                f"for investigation '{investigation_id}'"
            )

        updated_report = (
            state.report.model_copy(update={"review_status": review.decision.value})
            if state.report is not None
            else None
        )
        next_status = state.status
        if state.status == InvestigationStatus.WAITING_FOR_REVIEW and review.decision in {
            ReviewDecision.ACCEPTED,
            ReviewDecision.REJECTED,
        }:
            validate_investigation_transition(state.status, InvestigationStatus.COMPLETED)
            next_status = InvestigationStatus.COMPLETED

        updated = state.model_copy(
            update={
                "status": next_status,
                "report": updated_report,
                "reviews": [*state.reviews, review],
                "updated_at": datetime.now(UTC),
            }
        )
        await self._store.save(updated)
        await self._record_audit(
            AuditActionType.REVIEW_SUBMITTED,
            actor=review.reviewer,
            resource_type="investigation",
            resource_id=investigation_id,
            details={
                "decision": review.decision.value,
                "report_version": str(review.report_version),
            },
        )
        self._emit_event(
            investigation_id,
            InvestigationEventType.REVIEW_REQUESTED,
            updated.status,
            updated.current_step,
            f"Review submitted: {review.decision.value}",
        )

        if review.decision == ReviewDecision.NEEDS_MORE_INVESTIGATION:
            re_run = updated.model_copy(
                update={
                    "status": InvestigationStatus.RUNNING,
                    "current_step": "reinvestigating",
                    "review_cycles_used": state.review_cycles_used + 1,
                    "completed_at": None,
                    "updated_at": datetime.now(UTC),
                }
            )
            await self._store.save(re_run)
            self._launch_task(re_run)
            return re_run

        return updated

    @staticmethod
    def _validate_recoverable_state(state: InvestigationState) -> str | None:
        if not state.checkpoint_thread_id:
            return "Missing checkpoint_thread_id for recovery"
        if (
            state.iteration > 0
            or state.current_step
            in {"plan_investigation", "gather_evidence", "evaluate_hypotheses", "reinvestigating"}
        ) and state.plan is None:
            return (
                f"Corrupt checkpoint: step '{state.current_step}' (iteration={state.iteration}) "
                "has no persisted investigation plan"
            )
        return None

    async def recover_interrupted_report(
        self, mode: StartupRecoveryMode = StartupRecoveryMode.RESUME
    ) -> RecoveryReport:
        """Reconcile investigations left in RUNNING or QUEUED state after a process restart."""
        resumed_ids: list[str] = []
        paused_ids: list[str] = []
        failed_ids: list[str] = []
        all_states = await self._store.list_all()
        for state in all_states:
            if (
                state.status in {InvestigationStatus.RUNNING, InvestigationStatus.QUEUED}
                and state.investigation_id not in self._tasks
            ):
                invalid_reason = self._validate_recoverable_state(state)
                if invalid_reason is not None:
                    now = datetime.now(UTC)
                    failed = state.model_copy(
                        update={
                            "status": InvestigationStatus.FAILED,
                            "current_step": "recovery_failed",
                            "failure_reason": invalid_reason,
                            "completed_at": now,
                            "updated_at": now,
                        }
                    )
                    await self._store.save(failed)
                    self._emit_event(
                        state.investigation_id,
                        InvestigationEventType.INVESTIGATION_FAILED,
                        failed.status,
                        failed.current_step,
                        invalid_reason,
                    )
                    await self._record_audit(
                        AuditActionType.INVESTIGATION_RECOVERY_FAILED,
                        actor="system",
                        resource_type="investigation",
                        resource_id=state.investigation_id,
                        details={"reason": invalid_reason},
                    )
                    failed_ids.append(state.investigation_id)
                    continue

                if mode == StartupRecoveryMode.PAUSE:
                    now = datetime.now(UTC)
                    paused = state.model_copy(
                        update={
                            "status": InvestigationStatus.PAUSED,
                            "current_step": "paused_on_recovery",
                            "updated_at": now,
                        }
                    )
                    await self._store.save(paused)
                    self._emit_event(
                        state.investigation_id,
                        InvestigationEventType.INVESTIGATION_RESUMED,
                        paused.status,
                        paused.current_step,
                        "Reconciled interrupted investigation to PAUSED on startup",
                    )
                    paused_ids.append(state.investigation_id)
                    continue

                self._emit_event(
                    state.investigation_id,
                    InvestigationEventType.INVESTIGATION_RESUMED,
                    state.status,
                    state.current_step,
                    "Recovered interrupted investigation on startup",
                )
                get_telemetry().metrics.record_checkpoint("recover")
                self._launch_task(state)
                resumed_ids.append(state.investigation_id)

        return RecoveryReport(
            mode=mode,
            resumed_ids=resumed_ids,
            paused_ids=paused_ids,
            failed_ids=failed_ids,
        )

    async def recover_interrupted(
        self, mode: StartupRecoveryMode = StartupRecoveryMode.RESUME
    ) -> list[str]:
        """Recover investigations left in RUNNING or QUEUED state after a process restart."""
        report = await self.recover_interrupted_report(mode=mode)
        return [*report.resumed_ids, *report.paused_ids]

    async def shutdown(self, grace_seconds: float = 25.0) -> list[str]:
        """Gracefully drain active tasks or checkpoint them as PAUSED before exit."""
        active = {inv_id: task for inv_id, task in self._tasks.items() if not task.done()}
        if not active:
            return []

        for inv_id in active:
            ev = self._cancel_events.get(inv_id)
            if ev is not None:
                ev.set()

        done, pending = await asyncio.wait(active.values(), timeout=grace_seconds)
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

        paused_ids: list[str] = []
        for inv_id in active:
            state = await self._store.get(inv_id)
            if state is not None and state.status in {
                InvestigationStatus.RUNNING,
                InvestigationStatus.QUEUED,
                InvestigationStatus.CANCELLED,
            }:
                now = datetime.now(UTC)
                paused = state.model_copy(
                    update={
                        "status": InvestigationStatus.PAUSED,
                        "current_step": "paused_on_shutdown",
                        "updated_at": now,
                    }
                )
                await self._store.save(paused)
                paused_ids.append(inv_id)
        return paused_ids

    async def wait_for_completion(self, investigation_id: str) -> InvestigationState:
        """Await the background task for an investigation."""
        task = self._tasks.get(investigation_id)
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
        return await self.get_investigation(investigation_id)

    def _launch_task(self, state: InvestigationState) -> None:
        if state.investigation_id in self._tasks and not self._tasks[state.investigation_id].done():
            return
        cancel_event = asyncio.Event()
        self._cancel_events[state.investigation_id] = cancel_event
        otel_carrier = get_telemetry().inject_context()
        task = asyncio.create_task(self._execute(state, cancel_event, otel_carrier=otel_carrier))
        self._tasks[state.investigation_id] = task

    async def _load_service_lookup(self) -> dict[str, object]:
        if self._service_store is None:
            return {}
        services = await self._service_store.list_all(active_only=True)
        return {svc.name: svc for svc in services}

    async def _execute(
        self,
        initial_state: InvestigationState,
        cancel_event: asyncio.Event,
        *,
        otel_carrier: dict[str, str] | None = None,
    ) -> None:
        inv_id = initial_state.investigation_id
        telemetry = get_telemetry()
        parent_ctx = telemetry.extract_context(otel_carrier or {})
        ctx_token = otel_context.attach(parent_ctx)
        log_tokens = set_log_context(
            incident_id=initial_state.incident.incident_id,
            investigation_id=inv_id,
        )
        t_start = time.monotonic()
        now = datetime.now(UTC)
        running_state = initial_state.model_copy(
            update={
                "status": InvestigationStatus.RUNNING,
                "started_at": initial_state.started_at or now,
                "updated_at": now,
            }
        )
        await self._store.save(running_state)
        telemetry.metrics.record_investigation_transition(running_state.status.value)
        telemetry.metrics.update_active_investigations(1, running_state.status.value)
        self._emit_event(
            inv_id,
            InvestigationEventType.INVESTIGATION_STARTED,
            running_state.status,
            running_state.current_step,
        )

        tracker = ExecutionBudgetTracker(
            limits=self._limits,
            cancel_event=cancel_event,
            initial_iterations=running_state.iteration,
            initial_tool_calls=running_state.tool_calls_used,
            initial_evidence_count=len(running_state.evidence),
        )

        async def _on_checkpoint(
            checkpoint_state: InvestigationState,
            event_type: InvestigationEventType,
        ) -> None:
            await self._store.save(checkpoint_state)
            telemetry.metrics.record_checkpoint("save")
            self._emit_event(
                inv_id,
                event_type,
                checkpoint_state.status,
                checkpoint_state.current_step,
            )

        service_lookup = await self._load_service_lookup()
        graph = build_investigation_graph(
            providers=self._providers,
            model=self._model,
            tracker=tracker,
            on_checkpoint=_on_checkpoint,
            service_lookup=service_lookup,  # type: ignore[arg-type]
        )

        try:
            with telemetry.tracer.start_as_current_span("investigation.execute") as span:
                span.set_attribute("investigation_id", inv_id)
                span.set_attribute("incident_id", initial_state.incident.incident_id)
                try:
                    final_graph_state = await graph.ainvoke(
                        {
                            "investigation": running_state,
                            "category": running_state.plan.incident_category
                            if running_state.plan
                            else "",
                            "needs_more_evidence": False,
                        }
                    )
                    final_inv = final_graph_state["investigation"]
                    telemetry.metrics.record_investigation_transition(final_inv.status.value)
                    telemetry.metrics.record_investigation_duration(
                        final_inv.status.value,
                        time.monotonic() - t_start,
                    )
                    self._emit_event(
                        inv_id,
                        InvestigationEventType.INVESTIGATION_COMPLETED,
                        final_inv.status,
                        final_inv.current_step,
                    )
                except (InvestigationCancelledError, asyncio.CancelledError):
                    current = await self._store.get(inv_id) or running_state
                    now = datetime.now(UTC)
                    cancelled = current.model_copy(
                        update={
                            "status": InvestigationStatus.CANCELLED,
                            "current_step": "cancelled",
                            "completed_at": now,
                            "updated_at": now,
                        }
                    )
                    await self._store.save(cancelled)
                    telemetry.metrics.record_investigation_transition(cancelled.status.value)
                    telemetry.metrics.record_investigation_duration(
                        cancelled.status.value,
                        time.monotonic() - t_start,
                    )
                    self._emit_event(
                        inv_id,
                        InvestigationEventType.INVESTIGATION_CANCELLED,
                        cancelled.status,
                        cancelled.current_step,
                    )
                except Exception as exc:
                    span.record_exception(exc)
                    span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
                    current = await self._store.get(inv_id) or running_state
                    now = datetime.now(UTC)
                    failed = current.model_copy(
                        update={
                            "status": InvestigationStatus.FAILED,
                            "current_step": "failed",
                            "failure_reason": str(exc)[:2048],
                            "completed_at": now,
                            "updated_at": now,
                        }
                    )
                    await self._store.save(failed)
                    telemetry.metrics.record_investigation_transition(failed.status.value)
                    telemetry.metrics.record_investigation_duration(
                        failed.status.value,
                        time.monotonic() - t_start,
                    )
                    self._emit_event(
                        inv_id,
                        InvestigationEventType.INVESTIGATION_FAILED,
                        failed.status,
                        failed.current_step,
                        str(exc),
                    )
        finally:
            telemetry.metrics.update_active_investigations(-1, running_state.status.value)
            reset_log_context(log_tokens)
            otel_context.detach(ctx_token)
            self._tasks.pop(inv_id, None)
            self._cancel_events.pop(inv_id, None)
