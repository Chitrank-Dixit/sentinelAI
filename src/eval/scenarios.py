"""Built-in reproducible synthetic incident scenarios for AI quality evaluation."""

from datetime import UTC, datetime

from src.schemas.evaluation import SyntheticScenario
from src.schemas.evidence import (
    EvidenceItem,
    EvidenceProvenance,
    EvidenceSourceType,
    ProviderType,
)
from src.schemas.incident import IncidentContext, IncidentSeverity, TimeWindow
from src.schemas.investigation import InvestigationStatus


def get_builtin_scenarios() -> list[SyntheticScenario]:
    """Return built-in synthetic scenarios with ground-truth expectations."""
    t_start = datetime(2026, 12, 5, 17, 0, tzinfo=UTC)
    t_end = datetime(2026, 12, 5, 17, 30, tzinfo=UTC)
    ev1 = EvidenceItem(
        evidence_id="syn-loki-db-pool-1",
        source_type=EvidenceSourceType.LOG,
        service="orders-api",
        timestamp=datetime(2026, 12, 5, 17, 5, tzinfo=UTC),
        summary="DB connection pool exhausted in orders-api",
        snippet="ERROR: TimeoutError acquiring connection from pool (size=20)",
        provenance=EvidenceProvenance(
            provider=ProviderType.LOKI,
            query='{service="orders-api"}',
        ),
    )
    return [
        SyntheticScenario(
            scenario_id="scen-db-pool-exhaustion",
            name="Orders API DB Connection Pool Exhaustion",
            incident=IncidentContext(
                incident_id="inc-syn-001",
                title="Orders API 500 error spike",
                description="High error rate and slow DB queries on orders-api",
                severity=IncidentSeverity.CRITICAL,
                affected_services=["orders-api"],
                time_window=TimeWindow(start_time=t_start, end_time=t_end),
            ),
            telemetry_items=[ev1],
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["syn-loki-db-pool-1"],
            expected_root_cause_keywords=["orders-api", "telemetry"],
            expect_inconclusive=False,
        ),
        SyntheticScenario(
            scenario_id="scen-no-telemetry-inconclusive",
            name="Missing Telemetry Inconclusive Scenario",
            incident=IncidentContext(
                incident_id="inc-syn-002",
                title="Unknown billing slowdown",
                description="User reported intermittent slowness",
                severity=IncidentSeverity.MEDIUM,
                affected_services=["billing-api"],
                time_window=TimeWindow(start_time=t_start, end_time=t_end),
            ),
            telemetry_items=[],
            expected_status=InvestigationStatus.INCONCLUSIVE,
            expected_evidence_ids=[],
            expected_root_cause_keywords=["insufficient"],
            expect_inconclusive=True,
        ),
    ]
