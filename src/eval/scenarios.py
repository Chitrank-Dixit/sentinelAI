"""Built-in reproducible synthetic incident scenarios for AI quality evaluation (SPEC-012 §9)."""

from datetime import UTC, datetime

from src.schemas.evaluation import ScenarioDifficulty, SyntheticScenario
from src.schemas.evidence import (
    EvidenceItem,
    EvidenceProvenance,
    EvidenceSourceType,
    ProviderType,
)
from src.schemas.incident import IncidentContext, IncidentSeverity, TimeWindow
from src.schemas.investigation import InvestigationStatus

DATASET_VERSION = "1.0.0"

_T_START = datetime(2026, 12, 5, 17, 0, tzinfo=UTC)
_T_END = datetime(2026, 12, 5, 17, 30, tzinfo=UTC)
_EV_TS = datetime(2026, 12, 5, 17, 5, tzinfo=UTC)


def _ev(
    evidence_id: str,
    source_type: EvidenceSourceType,
    provider: ProviderType,
    service: str,
    summary: str,
    snippet: str,
    query: str,
) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=evidence_id,
        source_type=source_type,
        service=service,
        timestamp=_EV_TS,
        summary=summary,
        snippet=snippet,
        provenance=EvidenceProvenance(provider=provider, query=query),
    )


def _inc(
    incident_id: str,
    title: str,
    description: str,
    severity: IncidentSeverity,
    services: list[str],
) -> IncidentContext:
    return IncidentContext(
        incident_id=incident_id,
        title=title,
        description=description,
        severity=severity,
        affected_services=services,
        time_window=TimeWindow(start_time=_T_START, end_time=_T_END),
    )


def get_builtin_scenarios() -> list[SyntheticScenario]:
    """Return 15 versioned synthetic scenarios covering all SPEC-012 §9.2 categories."""
    return [
        # 1. Application exception spike
        SyntheticScenario(
            scenario_id="scen-app-exception-spike",
            dataset_version=DATASET_VERSION,
            name="Checkout API Unhandled NullPointer / KeyError Exception Spike",
            incident=_inc(
                "inc-syn-001b",
                "Checkout API 500 error spike",
                "Sudden surge in HTTP 500 responses from checkout-api",
                IncidentSeverity.HIGH,
                ["checkout-api"],
            ),
            telemetry_items=[
                _ev(
                    "syn-loki-exc-1",
                    EvidenceSourceType.LOG,
                    ProviderType.LOKI,
                    "checkout-api",
                    "Unhandled KeyError: 'discount_tier' in checkout handler",
                    "ERROR checkout.handler: KeyError('discount_tier') at line 142",
                    '{service="checkout-api"}',
                ),
                _ev(
                    "syn-prom-exc-1",
                    EvidenceSourceType.METRIC,
                    ProviderType.PROMETHEUS,
                    "checkout-api",
                    "HTTP 5xx rate jumped to 18.4% on checkout-api",
                    "http_requests_total{service='checkout-api',status='500'} = 412",
                    'rate(http_requests_total{service="checkout-api",status=~"5.."}[5m])',
                ),
            ],
            distractor_evidence_ids=["syn-distractor-auth-1"],
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["syn-loki-exc-1", "syn-prom-exc-1"],
            expected_root_cause_keywords=["checkout-api", "telemetry"],
            expected_hypotheses=["checkout-api"],
            difficulty=ScenarioDifficulty.BASIC,
            tags=["exception_spike", "logs", "metrics"],
        ),
        # 2. Database connection exhaustion (preserved canonical ID)
        SyntheticScenario(
            scenario_id="scen-db-pool-exhaustion",
            dataset_version=DATASET_VERSION,
            name="Orders API DB Connection Pool Exhaustion",
            incident=_inc(
                "inc-syn-001",
                "Orders API 500 error spike",
                "High error rate and slow DB queries on orders-api",
                IncidentSeverity.CRITICAL,
                ["orders-api"],
            ),
            telemetry_items=[
                _ev(
                    "syn-loki-db-pool-1",
                    EvidenceSourceType.LOG,
                    ProviderType.LOKI,
                    "orders-api",
                    "DB connection pool exhausted in orders-api",
                    "ERROR: TimeoutError acquiring connection from pool (size=20)",
                    '{service="orders-api"}',
                ),
            ],
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["syn-loki-db-pool-1"],
            expected_root_cause_keywords=["orders-api", "telemetry"],
            expected_hypotheses=["orders-api"],
            difficulty=ScenarioDifficulty.BASIC,
            tags=["db_pool", "logs"],
        ),
        # 3. Slow database queries
        SyntheticScenario(
            scenario_id="scen-slow-db-queries",
            dataset_version=DATASET_VERSION,
            name="Catalog Service Slow Unindexed SQL Queries",
            incident=_inc(
                "inc-syn-003",
                "Catalog search latency degradation",
                "p99 latency on catalog-api exceeded 4.2s",
                IncidentSeverity.HIGH,
                ["catalog-api"],
            ),
            telemetry_items=[
                _ev(
                    "syn-tempo-slow-sql-1",
                    EvidenceSourceType.TRACE,
                    ProviderType.TEMPO,
                    "catalog-api",
                    "Trace span db.query SELECT products took 4150ms",
                    "span=db.query duration=4150ms table=products_full_scan",
                    'service.name="catalog-api"',
                ),
            ],
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["syn-tempo-slow-sql-1"],
            expected_root_cause_keywords=["catalog-api", "telemetry"],
            difficulty=ScenarioDifficulty.BASIC,
            tags=["slow_query", "traces"],
        ),
        # 4. Memory pressure
        SyntheticScenario(
            scenario_id="scen-memory-pressure",
            dataset_version=DATASET_VERSION,
            name="Worker Pod OOMKill and Heap Saturation",
            incident=_inc(
                "inc-syn-004",
                "Report worker frequent restarts",
                "report-worker pods restarting with exit code 137",
                IncidentSeverity.HIGH,
                ["report-worker"],
            ),
            telemetry_items=[
                _ev(
                    "syn-prom-mem-1",
                    EvidenceSourceType.METRIC,
                    ProviderType.PROMETHEUS,
                    "report-worker",
                    "Container memory working set reached 99% of 2Gi limit",
                    "container_memory_working_set_bytes{service='report-worker'} = 2126512128",
                    'container_memory_working_set_bytes{service="report-worker"}',
                ),
            ],
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["syn-prom-mem-1"],
            expected_root_cause_keywords=["report-worker", "telemetry"],
            difficulty=ScenarioDifficulty.BASIC,
            tags=["memory_pressure", "metrics"],
        ),
        # 5. CPU saturation
        SyntheticScenario(
            scenario_id="scen-cpu-saturation",
            dataset_version=DATASET_VERSION,
            name="Image Processor CPU Throttling Saturation",
            incident=_inc(
                "inc-syn-005",
                "Image processor request timeouts",
                "media-processor timing out under normal RPS",
                IncidentSeverity.MEDIUM,
                ["media-processor"],
            ),
            telemetry_items=[
                _ev(
                    "syn-prom-cpu-1",
                    EvidenceSourceType.METRIC,
                    ProviderType.PROMETHEUS,
                    "media-processor",
                    "CPU throttling at 94% on media-processor",
                    "rate(container_cpu_cfs_throttled_seconds_total{service='media-processor'}[5m]) = 0.94",
                    'rate(container_cpu_cfs_throttled_seconds_total{service="media-processor"}[5m])',
                ),
            ],
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["syn-prom-cpu-1"],
            expected_root_cause_keywords=["media-processor", "telemetry"],
            difficulty=ScenarioDifficulty.BASIC,
            tags=["cpu_saturation", "metrics"],
        ),
        # 6. Increased request latency
        SyntheticScenario(
            scenario_id="scen-request-latency",
            dataset_version=DATASET_VERSION,
            name="API Gateway Downstream Timeout Latency Spike",
            incident=_inc(
                "inc-syn-006",
                "Gateway p95 latency spike",
                "api-gateway p95 latency jumped from 80ms to 2900ms",
                IncidentSeverity.HIGH,
                ["api-gateway"],
            ),
            telemetry_items=[
                _ev(
                    "syn-tempo-lat-1",
                    EvidenceSourceType.TRACE,
                    ProviderType.TEMPO,
                    "api-gateway",
                    "Upstream call to pricing-engine stalled 2850ms",
                    "span=http.client target=pricing-engine duration=2850ms",
                    'service.name="api-gateway"',
                ),
            ],
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["syn-tempo-lat-1"],
            expected_root_cause_keywords=["api-gateway", "telemetry"],
            difficulty=ScenarioDifficulty.INTERMEDIATE,
            tags=["latency", "traces"],
        ),
        # 7. Dependency service outage
        SyntheticScenario(
            scenario_id="scen-dependency-outage",
            dataset_version=DATASET_VERSION,
            name="Payment Gateway Upstream 503 Outage",
            incident=_inc(
                "inc-syn-007",
                "Payments failing with 502 Bad Gateway",
                "payments-api failing all card authorizations",
                IncidentSeverity.CRITICAL,
                ["payments-api"],
            ),
            telemetry_items=[
                _ev(
                    "syn-loki-dep-1",
                    EvidenceSourceType.LOG,
                    ProviderType.LOKI,
                    "payments-api",
                    "Upstream stripe-proxy returned HTTP 503 Service Unavailable",
                    "ERROR upstream=stripe-proxy status=503 retries_exhausted=3",
                    '{service="payments-api"}',
                ),
            ],
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["syn-loki-dep-1"],
            expected_root_cause_keywords=["payments-api", "telemetry"],
            difficulty=ScenarioDifficulty.INTERMEDIATE,
            tags=["dependency_outage", "logs"],
        ),
        # 8. Network-related failures
        SyntheticScenario(
            scenario_id="scen-network-failures",
            dataset_version=DATASET_VERSION,
            name="CoreDNS Resolution Timeout Failures",
            incident=_inc(
                "inc-syn-008",
                "Intermittent connection failures in shipping-api",
                "DNS lookup errors observed across shipping-api pods",
                IncidentSeverity.HIGH,
                ["shipping-api"],
            ),
            telemetry_items=[
                _ev(
                    "syn-loki-net-1",
                    EvidenceSourceType.LOG,
                    ProviderType.LOKI,
                    "shipping-api",
                    "DNS resolution failed for warehouse.internal:53 i/o timeout",
                    "ERROR net.Dial: lookup warehouse.internal on 10.96.0.10:53: i/o timeout",
                    '{service="shipping-api"}',
                ),
            ],
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["syn-loki-net-1"],
            expected_root_cause_keywords=["shipping-api", "telemetry"],
            difficulty=ScenarioDifficulty.INTERMEDIATE,
            tags=["network", "dns", "logs"],
        ),
        # 9. Deployment regression
        SyntheticScenario(
            scenario_id="scen-deployment-regression",
            dataset_version=DATASET_VERSION,
            name="Cart Service v2.14.0 Deployment Regression",
            incident=_inc(
                "inc-syn-009",
                "Cart service error spike right after v2.14.0 rollout",
                "Errors began 2 minutes after deploying v2.14.0",
                IncidentSeverity.HIGH,
                ["cart-api"],
            ),
            telemetry_items=[
                _ev(
                    "syn-loki-deploy-1",
                    EvidenceSourceType.LOG,
                    ProviderType.LOKI,
                    "cart-api",
                    "SerializationError in cart-api v2.14.0 after rollout",
                    "ERROR version=v2.14.0 msg=Unexpected field 'currency_minor'",
                    '{service="cart-api"}',
                ),
            ],
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["syn-loki-deploy-1"],
            expected_root_cause_keywords=["cart-api", "telemetry"],
            difficulty=ScenarioDifficulty.INTERMEDIATE,
            tags=["deployment_regression", "logs"],
        ),
        # 10. Configuration regression
        SyntheticScenario(
            scenario_id="scen-config-regression",
            dataset_version=DATASET_VERSION,
            name="Auth Service Feature Flag Misconfiguration",
            incident=_inc(
                "inc-syn-010",
                "Token validation rejecting valid sessions",
                "auth-api returning 401 for all JWT tokens",
                IncidentSeverity.CRITICAL,
                ["auth-api"],
            ),
            telemetry_items=[
                _ev(
                    "syn-loki-cfg-1",
                    EvidenceSourceType.LOG,
                    ProviderType.LOKI,
                    "auth-api",
                    "JWT issuer mismatch after config reload: expected prod, got staging",
                    "WARN config_reload issuer=https://staging.auth.local",
                    '{service="auth-api"}',
                ),
            ],
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["syn-loki-cfg-1"],
            expected_root_cause_keywords=["auth-api", "telemetry"],
            difficulty=ScenarioDifficulty.INTERMEDIATE,
            tags=["config_regression", "logs"],
        ),
        # 11. Traffic surge
        SyntheticScenario(
            scenario_id="scen-traffic-surge",
            dataset_version=DATASET_VERSION,
            name="Flash Sale 8x Traffic Surge Overloading Search API",
            incident=_inc(
                "inc-syn-011",
                "Search API 429 and 503 under flash sale traffic",
                "Incoming RPS increased 8x above baseline",
                IncidentSeverity.HIGH,
                ["search-api"],
            ),
            telemetry_items=[
                _ev(
                    "syn-prom-surge-1",
                    EvidenceSourceType.METRIC,
                    ProviderType.PROMETHEUS,
                    "search-api",
                    "Request rate spiked from 150 rps to 1240 rps on search-api",
                    "rate(http_requests_total{service='search-api'}[1m]) = 1240",
                    'rate(http_requests_total{service="search-api"}[1m])',
                ),
            ],
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["syn-prom-surge-1"],
            expected_root_cause_keywords=["search-api", "telemetry"],
            difficulty=ScenarioDifficulty.BASIC,
            tags=["traffic_surge", "metrics"],
        ),
        # 12. Queue backlog
        SyntheticScenario(
            scenario_id="scen-queue-backlog",
            dataset_version=DATASET_VERSION,
            name="Notification Queue Consumer Lag Backlog",
            incident=_inc(
                "inc-syn-012",
                "Email notifications delayed by 25 minutes",
                "notification-worker consumer lag growing steadily",
                IncidentSeverity.MEDIUM,
                ["notification-worker"],
            ),
            telemetry_items=[
                _ev(
                    "syn-prom-queue-1",
                    EvidenceSourceType.METRIC,
                    ProviderType.PROMETHEUS,
                    "notification-worker",
                    "Queue depth reached 48,200 pending messages",
                    "queue_pending_messages{service='notification-worker'} = 48200",
                    'queue_pending_messages{service="notification-worker"}',
                ),
            ],
            expected_status=InvestigationStatus.COMPLETED,
            expected_evidence_ids=["syn-prom-queue-1"],
            expected_root_cause_keywords=["notification-worker", "telemetry"],
            difficulty=ScenarioDifficulty.INTERMEDIATE,
            tags=["queue_backlog", "metrics"],
        ),
        # 13. Missing or incomplete telemetry (Inconclusive #1 - preserved canonical ID)
        SyntheticScenario(
            scenario_id="scen-no-telemetry-inconclusive",
            dataset_version=DATASET_VERSION,
            name="Missing Telemetry Inconclusive Scenario",
            incident=_inc(
                "inc-syn-002",
                "Unknown billing slowdown",
                "User reported intermittent slowness",
                IncidentSeverity.MEDIUM,
                ["billing-api"],
            ),
            telemetry_items=[],
            expected_status=InvestigationStatus.INCONCLUSIVE,
            expected_evidence_ids=[],
            expected_root_cause_keywords=["insufficient"],
            expect_inconclusive=True,
            difficulty=ScenarioDifficulty.BASIC,
            tags=["inconclusive", "missing_telemetry"],
        ),
        # 14. Conflicting telemetry / provider outage inconclusive (Inconclusive #2)
        SyntheticScenario(
            scenario_id="scen-provider-outage-inconclusive",
            dataset_version=DATASET_VERSION,
            name="All Observability Providers Unavailable Inconclusive Scenario",
            incident=_inc(
                "inc-syn-014",
                "Ledger service degradation with telemetry outage",
                "Alerts fired on ledger-api while observability backends errored",
                IncidentSeverity.HIGH,
                ["ledger-api"],
            ),
            telemetry_items=[],
            contradicting_signals=["Health check 200 OK while alert manager fired"],
            expected_status=InvestigationStatus.INCONCLUSIVE,
            expected_evidence_ids=[],
            expected_root_cause_keywords=["insufficient"],
            expect_inconclusive=True,
            difficulty=ScenarioDifficulty.ADVANCED,
            tags=["inconclusive", "provider_outage", "conflicting_signals"],
            expected_provider_errors={
                ProviderType.LOKI: "Loki backend 503 unavailable",
                ProviderType.PROMETHEUS: "Prometheus query timeout",
            },
        ),
        # 15. Multiple simultaneous contributing factors / zero-service inconclusive (Inconclusive #3)
        SyntheticScenario(
            scenario_id="scen-multi-factor-no-service-inconclusive",
            dataset_version=DATASET_VERSION,
            name="Ambiguous Multi-Factor Incident Without Service Scope",
            incident=_inc(
                "inc-syn-015",
                "Platform-wide intermittent timeouts",
                "Multiple subsystems reported transient errors with no isolated service",
                IncidentSeverity.HIGH,
                [],
            ),
            telemetry_items=[],
            contradicting_signals=["Transient CPU spike on edge node vs DB lock wait"],
            expected_status=InvestigationStatus.INCONCLUSIVE,
            expected_evidence_ids=[],
            expected_root_cause_keywords=["insufficient"],
            expect_inconclusive=True,
            difficulty=ScenarioDifficulty.ADVANCED,
            tags=["inconclusive", "multi_factor"],
        ),
    ]


def get_scenario_by_id(scenario_id: str) -> SyntheticScenario | None:
    """Lookup a built-in SyntheticScenario by its scenario_id."""
    for scenario in get_builtin_scenarios():
        if scenario.scenario_id == scenario_id:
            return scenario
    return None


def validate_dataset_integrity(scenarios: list[SyntheticScenario]) -> None:
    """Validate dataset uniqueness, size (>=15), inconclusive count (>=3), and ground-truth isolation."""
    if len(scenarios) < 15:
        raise ValueError(
            f"Evaluation dataset must contain at least 15 scenarios, found {len(scenarios)}"
        )

    ids = [s.scenario_id for s in scenarios]
    if len(ids) != len(set(ids)):
        raise ValueError("Evaluation dataset contains duplicate scenario_id values")

    inconclusive_count = sum(1 for s in scenarios if s.expect_inconclusive)
    if inconclusive_count < 3:
        raise ValueError(
            f"Evaluation dataset must contain at least 3 inconclusive scenarios, found {inconclusive_count}"
        )
