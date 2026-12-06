"""Unit tests for Pydantic v2 domain schemas and configuration models."""

from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from src.config import AppConfig, ExecutionLimits, ModelConfig, ProviderEndpointConfig
from src.schemas.evidence import (
    EvidenceItem,
    EvidenceProvenance,
    EvidenceSourceType,
    ProviderType,
)
from src.schemas.incident import (
    HumanReviewFeedback,
    IncidentContext,
    IncidentSeverity,
    ReviewDecision,
    TimeWindow,
)
from src.schemas.investigation import ClaimType, Hypothesis, InvestigationState, InvestigationStatus


@pytest.mark.unit
class TestTimeWindow:
    """TC-02: TimeWindow validation and UTC normalization."""

    def test_valid_utc_time_window(self) -> None:
        start = datetime(2026, 1, 15, 10, 0, 0, tzinfo=UTC)
        end = datetime(2026, 1, 15, 10, 30, 0, tzinfo=UTC)
        tw = TimeWindow(start_time=start, end_time=end)
        assert tw.start_time == start
        assert tw.end_time == end
        assert tw.start_time.tzinfo == UTC
        assert tw.end_time.tzinfo == UTC

    def test_naive_datetimes_normalized_to_utc(self) -> None:
        start_naive = datetime(2026, 1, 15, 10, 0, 0)
        end_naive = datetime(2026, 1, 15, 10, 15, 0)
        tw = TimeWindow(start_time=start_naive, end_time=end_naive)
        assert tw.start_time.tzinfo == UTC
        assert tw.end_time.tzinfo == UTC
        assert tw.start_time == start_naive.replace(tzinfo=UTC)
        assert tw.end_time == end_naive.replace(tzinfo=UTC)

    def test_non_utc_timezone_converted_to_utc(self) -> None:
        plus_two = timezone(timedelta(hours=2))
        start = datetime(2026, 1, 15, 12, 0, 0, tzinfo=plus_two)
        end = datetime(2026, 1, 15, 13, 0, 0, tzinfo=plus_two)
        tw = TimeWindow(start_time=start, end_time=end)
        assert tw.start_time.tzinfo == UTC
        assert tw.start_time.hour == 10
        assert tw.end_time.hour == 11

    @pytest.mark.parametrize(
        ("start_offset", "end_offset"),
        [
            (0, 0),
            (10, 0),
            (5, -5),
        ],
    )
    def test_end_time_not_greater_than_start_time_raises(
        self, start_offset: int, end_offset: int
    ) -> None:
        base = datetime(2026, 1, 15, 10, 0, 0, tzinfo=UTC)
        with pytest.raises(
            ValidationError, match="end_time must be strictly greater than start_time"
        ):
            TimeWindow(
                start_time=base + timedelta(minutes=start_offset),
                end_time=base + timedelta(minutes=end_offset),
            )


@pytest.mark.unit
class TestHypothesis:
    """TC-03: Hypothesis evidence-citation and uncertainty invariant."""

    def test_empty_supporting_and_missing_raises(self) -> None:
        with pytest.raises(
            ValidationError,
            match="supporting_evidence_ids or explicitly declare missing_evidence",
        ):
            Hypothesis(
                hypothesis_id="hyp-1",
                statement="Database connection pool exhausted",
                rationale="Observed high latency",
                claim_type=ClaimType.HYPOTHESIS,
                confidence=0.7,
                confidence_rationale="Moderate correlation",
                supporting_evidence_ids=[],
                missing_evidence=[],
            )

    def test_valid_with_supporting_evidence_only(self) -> None:
        hyp = Hypothesis(
            hypothesis_id="hyp-1",
            statement="Database connection pool exhausted",
            rationale="Error logs confirm pool timeout",
            confidence=0.85,
            confidence_rationale="Direct log evidence",
            supporting_evidence_ids=["ev-001"],
        )
        assert hyp.supporting_evidence_ids == ["ev-001"]
        assert hyp.missing_evidence == []

    def test_valid_with_missing_evidence_only(self) -> None:
        hyp = Hypothesis(
            hypothesis_id="hyp-2",
            statement="Possible downstream payment-svc saturation",
            rationale="No direct evidence yet",
            confidence=0.2,
            confidence_rationale="Tentative pending trace data",
            supporting_evidence_ids=[],
            missing_evidence=["Tempo distributed traces for payment-svc"],
        )
        assert hyp.missing_evidence == ["Tempo distributed traces for payment-svc"]


@pytest.mark.unit
class TestEvidenceItemSanitization:
    """TC-04: EvidenceItem snippet null-byte stripping and length truncation."""

    def test_strips_null_bytes_and_truncates_to_2000_chars(self) -> None:
        raw_snippet = "abc\x00def\x00" + ("X" * 2500) + "\x00end"
        item = EvidenceItem(
            evidence_id="ev-oversized-1",
            source_type=EvidenceSourceType.LOG,
            service="checkout-api",
            timestamp=datetime(2026, 1, 15, 10, 5, 0, tzinfo=UTC),
            summary="Oversized log line",
            snippet=raw_snippet,
            provenance=EvidenceProvenance(
                provider=ProviderType.LOKI,
                query='{service="checkout-api"}',
            ),
        )
        assert "\x00" not in item.snippet
        assert len(item.snippet) == 2000
        assert item.snippet.startswith("abcdef")

    def test_short_snippet_with_null_bytes_cleaned(self) -> None:
        item = EvidenceItem(
            evidence_id="ev-null-1",
            source_type=EvidenceSourceType.METRIC,
            service="checkout-api",
            timestamp=datetime(2026, 1, 15, 10, 5, 0, tzinfo=UTC),
            summary="Metric with null bytes",
            snippet="up\x00=1\x00",
            provenance=EvidenceProvenance(
                provider=ProviderType.PROMETHEUS,
                query='up{service="checkout-api"}',
            ),
        )
        assert item.snippet == "up=1"


@pytest.mark.unit
class TestConfigExtraForbid:
    """TC-12: Unknown config fields rejected due to extra='forbid'."""

    def test_execution_limits_rejects_unknown_field(self) -> None:
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            ExecutionLimits(unknown_budget_field=999)  # type: ignore[call-arg]

    def test_app_config_rejects_unknown_field(self) -> None:
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            AppConfig(unexpected_setting="bad")  # type: ignore[call-arg]

    def test_model_config_rejects_invalid_base_url(self) -> None:
        with pytest.raises(ValidationError, match="base_url must use http:// or https://"):
            ModelConfig(base_url="ftp://internal-llm:11434")

    def test_provider_endpoint_config_strips_trailing_slash(self) -> None:
        cfg = ProviderEndpointConfig(enabled=True, base_url="http://loki:3100/")
        assert cfg.base_url == "http://loki:3100"


@pytest.mark.unit
class TestIncidentAndStateSchemas:
    """Additional schema contract checks."""

    def test_incident_context_deduplicates_services(self, sample_time_window: TimeWindow) -> None:
        ctx = IncidentContext(
            incident_id="inc-1",
            title="Latency spike",
            severity=IncidentSeverity.HIGH,
            affected_services=[" checkout-api ", "payment-svc", "checkout-api"],
            time_window=sample_time_window,
        )
        assert ctx.affected_services == ["checkout-api", "payment-svc"]

    def test_incident_context_rejects_blank_services(self, sample_time_window: TimeWindow) -> None:
        with pytest.raises(ValidationError, match="affected_services entries must not be blank"):
            IncidentContext(
                incident_id="inc-1",
                title="Latency spike",
                affected_services=["   ", ""],
                time_window=sample_time_window,
            )

    def test_investigation_state_defaults(self, sample_incident: IncidentContext) -> None:
        state = InvestigationState(investigation_id="inv-1", incident=sample_incident)
        assert state.status == InvestigationStatus.PENDING
        assert state.iteration == 0
        assert state.tool_calls_used == 0
        assert state.evidence == []
        assert state.reviews == []

    @pytest.mark.parametrize(
        ("raw_severity", "expected"),
        [
            ("sev1", IncidentSeverity.CRITICAL),
            ("SEV1", IncidentSeverity.CRITICAL),
            ("sev2", IncidentSeverity.HIGH),
            ("sev3", IncidentSeverity.MEDIUM),
            ("sev4", IncidentSeverity.LOW),
            ("critical", IncidentSeverity.CRITICAL),
        ],
    )
    def test_incident_severity_normalization(
        self,
        raw_severity: str,
        expected: IncidentSeverity,
        sample_time_window: TimeWindow,
    ) -> None:
        ctx = IncidentContext(
            incident_id="inc-sev",
            title="Severity test",
            severity=raw_severity,  # type: ignore[arg-type]
            affected_services=["checkout-api"],
            time_window=sample_time_window,
        )
        assert ctx.severity == expected

    def test_human_review_feedback_valid(self) -> None:
        fb = HumanReviewFeedback(
            reviewer="alice@example.com",
            decision=ReviewDecision.ACCEPTED,
            comment="Confirmed root cause.",
            additional_questions=["Check DB failover logs"],
        )
        assert fb.decision == ReviewDecision.ACCEPTED
        assert fb.submitted_at.tzinfo == UTC
