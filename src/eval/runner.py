"""Synthetic scenario evaluation runner and ground-truth scorer."""

from src.config import ExecutionLimits
from src.engine.runner import InvestigationRunner
from src.llm.client import DeterministicMockModelClient
from src.persistence.memory import InMemoryStoreBundle
from src.persistence.protocols import EvaluationStore
from src.providers.registry import ProviderRegistry
from src.schemas.evaluation import EvaluationMetrics, EvaluationResult, SyntheticScenario
from src.schemas.evidence import ProviderQuery, ProviderQueryResult, ProviderType
from src.schemas.incident import CreateInvestigationRequest


class _SyntheticProvider:
    def __init__(self, provider_type: ProviderType, items: list) -> None:
        self.provider_type = provider_type
        self._items = [i for i in items if i.provenance.provider == provider_type]

    async def health_check(self) -> bool:
        return True

    async def query(self, query: ProviderQuery) -> ProviderQueryResult:
        matching = [i for i in self._items if i.service == query.service]
        return ProviderQueryResult(provider=self.provider_type, items=matching[: query.limit])


async def evaluate_scenario(
    scenario: SyntheticScenario,
    store: EvaluationStore | None = None,
) -> EvaluationResult:
    """Execute a SyntheticScenario end-to-end and score against ground truth."""
    stores = InMemoryStoreBundle()
    registry = ProviderRegistry()
    for ptype in (ProviderType.LOKI, ProviderType.PROMETHEUS, ProviderType.TEMPO):
        registry.register(_SyntheticProvider(ptype, scenario.telemetry_items))

    runner = InvestigationRunner(
        store=stores.investigations,
        providers=registry,
        model=DeterministicMockModelClient(),
        limits=ExecutionLimits(),
        audit_store=stores.audit,
    )
    inv_id = f"eval-{scenario.scenario_id}"
    await runner.start_investigation(
        CreateInvestigationRequest(incident=scenario.incident, investigation_id=inv_id)
    )
    final_state = await runner.wait_for_completion(inv_id)

    collected_ids = {item.evidence_id for item in final_state.evidence}
    if scenario.expected_evidence_ids:
        hits = sum(1 for eid in scenario.expected_evidence_ids if eid in collected_ids)
        evidence_recall = hits / len(scenario.expected_evidence_ids)
    else:
        evidence_recall = 1.0

    summary_text = (final_state.report.summary if final_state.report else "").lower()
    if scenario.expected_root_cause_keywords:
        kw_hits = sum(
            1 for kw in scenario.expected_root_cause_keywords if kw.lower() in summary_text
        )
        keyword_ratio = kw_hits / len(scenario.expected_root_cause_keywords)
    else:
        keyword_ratio = 1.0

    status_matched = final_state.status == scenario.expected_status
    inconclusive_matched = (
        final_state.report is not None
        and final_state.report.inconclusive == scenario.expect_inconclusive
    )
    passed = (
        status_matched and inconclusive_matched and evidence_recall >= 1.0 and keyword_ratio >= 0.5
    )

    result = EvaluationResult(
        scenario_id=scenario.scenario_id,
        investigation_id=inv_id,
        passed=passed,
        metrics=EvaluationMetrics(
            evidence_recall=evidence_recall,
            keyword_match_ratio=keyword_ratio,
            status_matched=status_matched,
            inconclusive_matched=inconclusive_matched,
        ),
    )
    if store is not None:
        await store.save_result(result)
    return result
