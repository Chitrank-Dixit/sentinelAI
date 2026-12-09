"""LangGraph investigation workflow definition (SPEC-001 §7.1, SPEC-002 §8)."""

import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from opentelemetry.trace import Status, StatusCode

from src.engine.guardrails import ExecutionBudgetTracker
from src.engine.investigators import build_service_query
from src.llm.client import ModelClient
from src.providers.registry import ProviderRegistry
from src.schemas.investigation import (
    InvestigationEventType,
    InvestigationState,
    InvestigationStatus,
    IterationRecord,
    ToolExecutionRecord,
)
from src.schemas.service import ServiceRecord
from src.telemetry import get_telemetry

CheckpointCallback = Callable[[InvestigationState, InvestigationEventType], Awaitable[None]]


class GraphState(TypedDict):
    """Internal LangGraph state container."""

    investigation: InvestigationState
    category: str
    needs_more_evidence: bool


def build_investigation_graph(
    providers: ProviderRegistry,
    model: ModelClient,
    tracker: ExecutionBudgetTracker,
    on_checkpoint: CheckpointCallback | None = None,
    service_lookup: dict[str, ServiceRecord] | None = None,
) -> CompiledStateGraph:
    """Construct and compile the bounded, explainable LangGraph investigation workflow."""
    services_map = service_lookup or {}

    async def _checkpoint(
        inv: InvestigationState,
        step: str,
        event_type: InvestigationEventType,
    ) -> InvestigationState:
        usage = model.drain_usage()
        updated = inv.model_copy(
            update={
                "current_step": step,
                "model_usage": [*inv.model_usage, *usage],
                "updated_at": datetime.now(UTC),
            }
        )
        if on_checkpoint is not None:
            await on_checkpoint(updated, event_type)
        return updated

    async def classify_incident(graph_state: GraphState) -> GraphState:
        tracker.check_cancelled()
        inv = graph_state["investigation"]
        if inv.plan is not None:
            return {
                "investigation": inv,
                "category": inv.plan.incident_category,
                "needs_more_evidence": False,
            }
        category = await model.classify_incident(inv.incident)
        inv = await _checkpoint(
            inv, "classify_incident", InvestigationEventType.INVESTIGATION_STARTED
        )
        return {
            "investigation": inv,
            "category": category,
            "needs_more_evidence": False,
        }

    async def plan_investigation(graph_state: GraphState) -> GraphState:
        tracker.check_cancelled()
        inv = graph_state["investigation"]
        if inv.plan is not None:
            return graph_state
        plan = await model.create_plan(
            inv.incident,
            graph_state["category"],
            providers.available_providers(),
        )
        inv = inv.model_copy(update={"plan": plan})
        inv = await _checkpoint(inv, "plan_investigation", InvestigationEventType.PLAN_CREATED)
        return {**graph_state, "investigation": inv}

    async def gather_evidence(graph_state: GraphState) -> GraphState:
        tracker.check_cancelled()
        inv = graph_state["investigation"]
        if not tracker.can_iterate():
            return {**graph_state, "needs_more_evidence": False}

        iter_started = datetime.now(UTC)
        iteration = tracker.record_iteration()
        target_providers = (
            inv.plan.target_providers if inv.plan else providers.available_providers()
        )
        planned_queries = [
            build_service_query(provider, service, inv, services_map.get(service))
            for service in inv.incident.affected_services
            for provider in target_providers
        ]

        allowed_calls = tracker.consume_tool_calls(len(planned_queries))
        queries_to_run = planned_queries[:allowed_calls]

        existing_ids = {item.evidence_id for item in inv.evidence}
        new_evidence = list(inv.evidence)
        new_errors = list(inv.provider_errors)
        new_executions = list(inv.tool_executions)
        added_this_iter = 0
        errors_this_iter = 0

        if queries_to_run:
            if on_checkpoint is not None:
                await on_checkpoint(inv, InvestigationEventType.INVESTIGATOR_STARTED)
            started_at = datetime.now(UTC)
            t0 = time.monotonic()
            results = await providers.query_all(queries_to_run)
            duration_ms = (time.monotonic() - t0) * 1000.0
            if on_checkpoint is not None:
                await on_checkpoint(inv, InvestigationEventType.INVESTIGATOR_COMPLETED)

            for res in results:
                new_executions.append(
                    ToolExecutionRecord(
                        tool_name=f"query_{res.provider.value}",
                        provider=res.provider,
                        started_at=started_at,
                        duration_ms=duration_ms,
                        success=res.error is None,
                        items_returned=len(res.items),
                        error_message=res.error.message if res.error else None,
                    )
                )
                if res.error is not None:
                    new_errors.append(res.error)
                    errors_this_iter += 1
                for item in res.items:
                    if tracker.remaining_evidence_capacity() <= 0:
                        break
                    if item.evidence_id not in existing_ids:
                        existing_ids.add(item.evidence_id)
                        bound_item = item.model_copy(
                            update={"investigation_id": inv.investigation_id}
                        )
                        new_evidence.append(bound_item)
                        tracker.record_evidence(1)
                        added_this_iter += 1

        iter_rec = IterationRecord(
            iteration=iteration,
            started_at=iter_started,
            completed_at=datetime.now(UTC),
            evidence_added=added_this_iter,
            errors_recorded=errors_this_iter,
        )
        inv = inv.model_copy(
            update={
                "iteration": iteration,
                "tool_calls_used": tracker.tool_calls,
                "evidence": new_evidence,
                "provider_errors": new_errors,
                "tool_executions": new_executions,
                "iteration_history": [*inv.iteration_history, iter_rec],
            }
        )
        inv = await _checkpoint(inv, "gather_evidence", InvestigationEventType.EVIDENCE_COLLECTED)
        return {**graph_state, "investigation": inv}

    async def evaluate_hypotheses(graph_state: GraphState) -> GraphState:
        tracker.check_cancelled()
        inv = graph_state["investigation"]
        hypotheses, needs_more = await model.generate_hypotheses(
            inv.incident,
            inv.evidence,
            inv.iteration,
        )
        can_continue = needs_more and tracker.can_iterate() and tracker.remaining_tool_calls() > 0

        history = list(inv.iteration_history)
        if history:
            history[-1] = history[-1].model_copy(
                update={
                    "hypotheses_generated": len(hypotheses),
                    "needs_more_evidence": can_continue,
                }
            )

        inv = inv.model_copy(update={"hypotheses": hypotheses, "iteration_history": history})
        inv = await _checkpoint(
            inv, "evaluate_hypotheses", InvestigationEventType.HYPOTHESIS_GENERATED
        )
        event_type = (
            InvestigationEventType.ADDITIONAL_EVIDENCE_REQUIRED
            if can_continue
            else InvestigationEventType.HYPOTHESIS_EVALUATED
        )
        inv = await _checkpoint(inv, "evaluate_hypotheses", event_type)
        return {
            **graph_state,
            "investigation": inv,
            "needs_more_evidence": can_continue,
        }

    def should_continue(graph_state: GraphState) -> str:
        if graph_state["needs_more_evidence"]:
            return "gather_evidence"
        return "synthesize_report"

    async def synthesize_report(graph_state: GraphState) -> GraphState:
        tracker.check_cancelled()
        inv = graph_state["investigation"]
        next_version = len(inv.report_versions) + 1
        report = await model.synthesize_rca(inv, tracker.notes, version=next_version)
        final_status = (
            InvestigationStatus.INCONCLUSIVE
            if report.inconclusive
            else InvestigationStatus.COMPLETED
        )
        final_step = "inconclusive" if report.inconclusive else "completed"
        usage = model.drain_usage()
        prior_versions = [r.model_copy(update={"superseded": True}) for r in inv.report_versions]
        inv = inv.model_copy(
            update={
                "report": report,
                "report_versions": [*prior_versions, report],
                "model_usage": [*inv.model_usage, *usage],
                "status": final_status,
                "current_step": final_step,
                "completed_at": datetime.now(UTC),
                "updated_at": datetime.now(UTC),
            }
        )
        if on_checkpoint is not None:
            await on_checkpoint(inv, InvestigationEventType.REPORT_GENERATED)
        return {**graph_state, "investigation": inv, "needs_more_evidence": False}

    def _instrument_node(
        stage_name: str,
        fn: Callable[[GraphState], Awaitable[GraphState]],
    ) -> Callable[[GraphState], Awaitable[GraphState]]:
        async def _wrapped(graph_state: GraphState) -> GraphState:
            telemetry = get_telemetry()
            inv = graph_state["investigation"]
            t0 = time.monotonic()
            outcome = "success"
            with telemetry.tracer.start_as_current_span(f"langgraph.node.{stage_name}") as span:
                span.set_attribute("investigation_id", inv.investigation_id)
                span.set_attribute("workflow.stage", stage_name)
                span.set_attribute("iteration", inv.iteration)
                try:
                    return await fn(graph_state)
                except Exception as exc:
                    outcome = "error"
                    span.record_exception(exc)
                    span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
                    raise
                finally:
                    telemetry.metrics.record_stage_duration(
                        stage_name, outcome, time.monotonic() - t0
                    )

        return _wrapped

    workflow = StateGraph(GraphState)
    workflow.add_node("classify_incident", _instrument_node("classify_incident", classify_incident))
    workflow.add_node(
        "plan_investigation", _instrument_node("plan_investigation", plan_investigation)
    )
    workflow.add_node("gather_evidence", _instrument_node("gather_evidence", gather_evidence))
    workflow.add_node(
        "evaluate_hypotheses", _instrument_node("evaluate_hypotheses", evaluate_hypotheses)
    )
    workflow.add_node("synthesize_report", _instrument_node("synthesize_report", synthesize_report))

    workflow.add_edge(START, "classify_incident")
    workflow.add_edge("classify_incident", "plan_investigation")
    workflow.add_edge("plan_investigation", "gather_evidence")
    workflow.add_edge("gather_evidence", "evaluate_hypotheses")
    workflow.add_conditional_edges(
        "evaluate_hypotheses",
        should_continue,
        {
            "gather_evidence": "gather_evidence",
            "synthesize_report": "synthesize_report",
        },
    )
    workflow.add_edge("synthesize_report", END)

    return workflow.compile()
