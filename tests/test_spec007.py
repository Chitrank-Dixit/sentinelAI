"""SPEC-007 v1.1 (Evidence, Hypothesis, and RCA Data Contracts) test suite."""

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import jsonschema
import pytest
from pydantic import BaseModel, ValidationError

from src.config import ExecutionLimits
from src.engine.graph import build_investigation_graph
from src.engine.guardrails import ExecutionBudgetTracker
from src.llm.client import DeterministicMockModelClient
from src.providers.loki import LokiProvider
from src.providers.prometheus import PrometheusProvider
from src.providers.registry import ProviderRegistry
from src.providers.tempo import TempoProvider
from src.schemas import (
    ContractValidationError,
    ContractValidationIssue,
    EvidenceItem,
    EvidenceProvenance,
    EvidenceSourceType,
    HumanReviewFeedback,
    Hypothesis,
    IncidentContext,
    InvestigationState,
    ProviderQuery,
    ProviderType,
    RCAReport,
    ReviewDecision,
    TimelineEvent,
    validate_hypothesis_references,
    validate_investigation_integrity,
    validate_rca_references,
)
from src.schemas.export import (
    DRAFT_2020_12_DIALECT,
    SCHEMA_REGISTRY,
    build_draft_2020_12_schema,
    export_all_schemas,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTRACTS_DIR = REPO_ROOT / "contracts"


def _make_evidence(
    evidence_id: str = "ev-1",
    investigation_id: str | None = None,
    **overrides: object,
) -> EvidenceItem:
    defaults: dict[str, object] = {
        "evidence_id": evidence_id,
        "investigation_id": investigation_id,
        "source_type": EvidenceSourceType.LOG,
        "service": "checkout-api",
        "timestamp": datetime(2026, 1, 15, 10, 5, 0, tzinfo=UTC),
        "summary": "DB pool exhausted",
        "snippet": "ERROR connection pool timeout",
        "provenance": EvidenceProvenance(
            provider=ProviderType.LOKI,
            query='{service="checkout-api"}',
        ),
    }
    defaults.update(overrides)
    return EvidenceItem(**defaults)  # type: ignore[arg-type]


def _make_hypothesis(
    hypothesis_id: str = "hyp-1",
    supporting_evidence_ids: list[str] | None = None,
    contradicting_evidence_ids: list[str] | None = None,
    missing_evidence: list[str] | None = None,
) -> Hypothesis:
    return Hypothesis(
        hypothesis_id=hypothesis_id,
        statement="Database connection pool saturation caused 500s",
        rationale="Error logs show connection timeout during peak traffic",
        confidence=0.82,
        confidence_rationale="Supported by Loki logs",
        supporting_evidence_ids=(
            supporting_evidence_ids if supporting_evidence_ids is not None else ["ev-1"]
        ),
        contradicting_evidence_ids=contradicting_evidence_ids or [],
        missing_evidence=missing_evidence or [],
    )


class TestSpec007DataContracts:
    """TC-S7-01 through TC-S7-03 and TC-S7-11: Core contract fields and validation."""

    def test_tc_s7_01_evidence_item_defaults_bounds_and_timestamp_sync(self) -> None:
        """TC-S7-01: EvidenceItem schema_version, redacted, attributes, snippet, timestamp_available."""
        item = _make_evidence()
        assert item.schema_version == "1.0"
        assert item.redacted is False
        assert item.timestamp_available is True

        # Missing timestamp syncs timestamp_available to False
        no_ts = _make_evidence(timestamp=None, timestamp_available=True)
        assert no_ts.timestamp is None
        assert no_ts.timestamp_available is False

        # Snippet truncated to max 2000 chars and NUL stripped
        long_snippet = "a\x00" + "b" * 2500
        bounded = _make_evidence(snippet=long_snippet)
        assert len(bounded.snippet) == 2000
        assert "\x00" not in bounded.snippet

        # Attributes <= 50 keys, key <= 128, value <= 1024
        with pytest.raises(ValidationError):
            _make_evidence(attributes={f"k{i}": "v" for i in range(51)})

        with pytest.raises(ValidationError):
            _make_evidence(attributes={"k" * 129: "v"})

        with pytest.raises(ValidationError):
            _make_evidence(attributes={"k": "v" * 1025})

        # Boundary: exactly 50 keys, key=128, value=1024 is valid
        ok_attrs = {f"k{i}": "v" for i in range(49)}
        ok_attrs["k" * 128] = "v" * 1024
        valid_item = _make_evidence(attributes=ok_attrs)
        assert len(valid_item.attributes) == 50

    def test_tc_s7_02_hypothesis_schema_version_and_evidence_or_uncertainty(self) -> None:
        """TC-S7-02: Hypothesis schema_version and require_evidence_or_uncertainty validator."""
        hyp = _make_hypothesis()
        assert hyp.schema_version == "1.0"

        # Valid when supporting_evidence_ids is empty but missing_evidence is declared
        uncertain_hyp = _make_hypothesis(
            supporting_evidence_ids=[],
            missing_evidence=["No DB metrics available"],
        )
        assert uncertain_hyp.missing_evidence == ["No DB metrics available"]

        # Rejected when neither supporting_evidence_ids nor missing_evidence is provided
        with pytest.raises(ValidationError, match="supporting_evidence_ids"):
            _make_hypothesis(supporting_evidence_ids=[], missing_evidence=[])

    def test_tc_s7_03_rca_report_fields_and_to_markdown(self) -> None:
        """TC-S7-03: RCAReport schema_version, superseded, inconclusive, and to_markdown()."""
        hyp = _make_hypothesis()
        report = RCAReport(
            report_id="rep-1",
            incident_id="inc-1",
            investigation_id="inv-1",
            summary="Connection pool exhausted due to slow queries.",
            affected_services=["checkout-api"],
            incident_timeline=[
                TimelineEvent(
                    timestamp=datetime(2026, 1, 15, 10, 5, 0, tzinfo=UTC),
                    description="Timeout spike observed",
                    evidence_ids=["ev-1"],
                )
            ],
            observed_facts=["Loki reported connection timeouts"],
            ranked_hypotheses=[hyp],
            supporting_evidence_ids=["ev-1"],
            confidence_assessment="High confidence",
            uncertainty_notes=["No DB slow query log"],
            recommended_next_steps=["Increase pool size"],
            inconclusive=True,
        )
        assert report.schema_version == "1.0"
        assert report.superseded is False
        assert report.inconclusive is True

        md = report.to_markdown()
        assert "# RCA Report v1 (rep-1)" in md
        assert "**Incident ID**: inc-1" in md
        assert "**Investigation ID**: inv-1" in md
        assert "**Inconclusive**: True" in md
        assert "## 1. Summary" in md
        assert "Connection pool exhausted due to slow queries." in md
        assert "## 5. Ranked Hypotheses" in md
        assert "hyp-1" in md
        assert "## 7. Recommended Next Steps" in md

    @pytest.mark.parametrize(
        ("model_cls", "valid_kwargs"),
        [
            (
                EvidenceItem,
                {
                    "evidence_id": "ev-1",
                    "source_type": EvidenceSourceType.LOG,
                    "service": "checkout-api",
                    "summary": "Log summary",
                    "snippet": "ERROR timeout",
                    "provenance": EvidenceProvenance(
                        provider=ProviderType.LOKI,
                        query='{service="checkout-api"}',
                    ),
                },
            ),
            (
                Hypothesis,
                {
                    "hypothesis_id": "hyp-1",
                    "statement": "DB saturation",
                    "rationale": "Timeout logs",
                    "confidence": 0.7,
                    "confidence_rationale": "Consistent logs",
                    "supporting_evidence_ids": ["ev-1"],
                },
            ),
            (
                RCAReport,
                {
                    "summary": "Root cause summary",
                },
            ),
            (
                HumanReviewFeedback,
                {
                    "reviewer": "alice@example.com",
                    "decision": ReviewDecision.ACCEPTED,
                },
            ),
        ],
    )
    def test_tc_s7_11_extra_forbid_rejects_unknown_fields(
        self, model_cls: type[BaseModel], valid_kwargs: dict[str, object]
    ) -> None:
        """TC-S7-11: extra='forbid' rejects unknown fields across core contracts."""
        with pytest.raises(ValidationError):
            model_cls(**valid_kwargs, unexpected_extra_field="boom")


class TestSpec007ReferentialIntegrity:
    """TC-S7-04 through TC-S7-06: Semantic referential-integrity validation."""

    def test_tc_s7_04_validate_hypothesis_references(self) -> None:
        """TC-S7-04: Detect dangling supporting and contradicting evidence IDs."""
        valid_hyp = _make_hypothesis(
            supporting_evidence_ids=["ev-1"],
            contradicting_evidence_ids=["ev-2"],
        )
        assert validate_hypothesis_references(valid_hyp, {"ev-1", "ev-2"}) == []

        dangling_hyp = _make_hypothesis(
            supporting_evidence_ids=["ev-1", "ev-missing-sup"],
            contradicting_evidence_ids=["ev-missing-con"],
        )
        issues = validate_hypothesis_references(dangling_hyp, {"ev-1"}, raise_on_error=False)
        assert len(issues) == 2
        assert {i.field for i in issues} == {
            "supporting_evidence_ids",
            "contradicting_evidence_ids",
        }
        assert all(isinstance(i, ContractValidationIssue) for i in issues)

        with pytest.raises(ContractValidationError) as exc_info:
            validate_hypothesis_references(dangling_hyp, {"ev-1"}, raise_on_error=True)
        assert len(exc_info.value.issues) == 2

    def test_tc_s7_05_validate_rca_references(self) -> None:
        """TC-S7-05: Detect dangling evidence/hypothesis refs across RCAReport."""
        bad_hyp = _make_hypothesis(
            hypothesis_id="hyp-unknown",
            supporting_evidence_ids=["ev-missing-hyp"],
        )
        report = RCAReport(
            report_id="rep-1",
            summary="Summary",
            supporting_evidence_ids=["ev-missing-sup"],
            contradicting_evidence_ids=["ev-missing-con"],
            incident_timeline=[
                TimelineEvent(
                    description="Event",
                    evidence_ids=["ev-1", "ev-missing-tl"],
                )
            ],
            ranked_hypotheses=[bad_hyp],
        )

        issues = validate_rca_references(
            report,
            valid_evidence_ids={"ev-1"},
            valid_hypothesis_ids={"hyp-1"},
            raise_on_error=False,
        )
        fields = {i.field for i in issues}
        assert "supporting_evidence_ids" in fields
        assert "contradicting_evidence_ids" in fields
        assert "incident_timeline[0].evidence_ids" in fields
        assert "ranked_hypotheses" in fields
        assert len(issues) == 5

        with pytest.raises(ContractValidationError):
            validate_rca_references(
                report,
                valid_evidence_ids={"ev-1"},
                valid_hypothesis_ids={"hyp-1"},
                raise_on_error=True,
            )

    def test_tc_s7_06_validate_investigation_integrity(
        self, sample_incident: IncidentContext
    ) -> None:
        """TC-S7-06: Validate full InvestigationState referential integrity."""
        ev1 = _make_evidence(evidence_id="ev-1", investigation_id="inv-1")
        hyp1 = _make_hypothesis(hypothesis_id="hyp-1", supporting_evidence_ids=["ev-1"])
        rep1 = RCAReport(
            report_id="rep-1",
            incident_id=sample_incident.incident_id,
            investigation_id="inv-1",
            summary="Valid report",
            supporting_evidence_ids=["ev-1"],
            ranked_hypotheses=[hyp1],
        )
        valid_state = InvestigationState(
            investigation_id="inv-1",
            incident=sample_incident,
            evidence=[ev1],
            hypotheses=[hyp1],
            report=rep1,
            report_versions=[rep1],
        )
        assert validate_investigation_integrity(valid_state, raise_on_error=True) == []

        # Broken state: cross-investigation evidence + dangling report reference
        foreign_ev = _make_evidence(evidence_id="ev-foreign", investigation_id="inv-other")
        broken_rep = RCAReport(
            report_id="rep-bad",
            summary="Broken report",
            supporting_evidence_ids=["ev-nonexistent"],
        )
        broken_state = InvestigationState(
            investigation_id="inv-1",
            incident=sample_incident,
            evidence=[ev1, foreign_ev],
            hypotheses=[hyp1],
            report=broken_rep,
            report_versions=[rep1],
        )

        issues = validate_investigation_integrity(broken_state, raise_on_error=False)
        assert len(issues) == 2
        assert all(isinstance(i, ContractValidationIssue) for i in issues)
        assert {i.entity_type for i in issues} == {"evidence", "rca_report"}

        with pytest.raises(ContractValidationError) as exc_info:
            validate_investigation_integrity(broken_state, raise_on_error=True)
        assert len(exc_info.value.issues) == 2


class TestSpec007SchemasAndExamples:
    """TC-S7-07 and TC-S7-08: Draft 2020-12 JSON Schema export and example validation."""

    def test_tc_s7_07_draft_2020_12_schema_export_and_registry(self, tmp_path: Path) -> None:
        """TC-S7-07: build_draft_2020_12_schema and export_all_schemas produce valid schemas."""
        assert len(SCHEMA_REGISTRY) >= 10

        written = export_all_schemas(tmp_path)
        assert len(written) == len(SCHEMA_REGISTRY)

        for rel_path, (model, expected_id) in SCHEMA_REGISTRY.items():
            built = build_draft_2020_12_schema(model, expected_id)
            assert built["$schema"] == DRAFT_2020_12_DIALECT
            assert built["$id"] == expected_id
            jsonschema.Draft202012Validator.check_schema(built)

            exported_file = tmp_path / rel_path
            assert exported_file.exists()
            exported_data = json.loads(exported_file.read_text(encoding="utf-8"))
            assert exported_data["$schema"] == DRAFT_2020_12_DIALECT
            assert exported_data["$id"] == expected_id
            jsonschema.Draft202012Validator.check_schema(exported_data)

            committed_file = CONTRACTS_DIR / "schemas" / rel_path
            assert committed_file.exists(), f"Missing committed schema: {committed_file}"
            committed_data = json.loads(committed_file.read_text(encoding="utf-8"))
            assert committed_data["$schema"] == DRAFT_2020_12_DIALECT
            assert committed_data["$id"] == expected_id
            jsonschema.Draft202012Validator.check_schema(committed_data)

    @pytest.mark.parametrize(
        ("example_rel", "schema_rel", "model_cls"),
        [
            (
                "evidence/evidence-loki.json",
                "evidence/evidence.schema.json",
                EvidenceItem,
            ),
            (
                "hypotheses/hypothesis-db-pool.json",
                "hypothesis/hypothesis.schema.json",
                Hypothesis,
            ),
            (
                "reports/rca-report-v1.json",
                "rca/rca-report.schema.json",
                RCAReport,
            ),
            (
                "reports/rca-report-inconclusive.json",
                "rca/rca-report.schema.json",
                RCAReport,
            ),
            (
                "reviews/human-review-accepted.json",
                "review/human-review.schema.json",
                HumanReviewFeedback,
            ),
        ],
    )
    def test_tc_s7_08_examples_validate_against_pydantic_and_json_schema(
        self,
        example_rel: str,
        schema_rel: str,
        model_cls: type[BaseModel],
    ) -> None:
        """TC-S7-08: All 5 example files validate against Pydantic v2 and Draft 2020-12 JSON Schema."""
        example_path = CONTRACTS_DIR / "examples" / example_rel
        schema_path = CONTRACTS_DIR / "schemas" / schema_rel

        assert example_path.exists()
        assert schema_path.exists()

        payload = json.loads(example_path.read_text(encoding="utf-8"))
        schema = json.loads(schema_path.read_text(encoding="utf-8"))

        # Validate against Pydantic v2 model
        instance = model_cls.model_validate(payload)
        assert instance is not None

        # Validate against exported Draft 2020-12 JSON Schema
        validator = jsonschema.Draft202012Validator(
            schema,
            format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER,
        )
        validator.validate(payload)


class TestSpec007EngineAndProviders:
    """TC-S7-09 and TC-S7-10: Superseding report versions and provider redaction."""

    async def test_tc_s7_09_synthesize_report_marks_prior_versions_superseded(
        self,
        sample_incident: IncidentContext,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
    ) -> None:
        """TC-S7-09: synthesize_report marks prior report_versions superseded=True on v2+."""
        tracker = ExecutionBudgetTracker(default_limits)
        graph = build_investigation_graph(
            providers=mock_provider_registry,
            model=mock_model,
            tracker=tracker,
        )

        v1_report = RCAReport(
            report_id="rep-v1",
            version=1,
            superseded=False,
            incident_id=sample_incident.incident_id,
            investigation_id="inv-s7-09",
            summary="Initial v1 report",
        )
        inv = InvestigationState(
            investigation_id="inv-s7-09",
            incident=sample_incident,
            report=v1_report,
            report_versions=[v1_report],
        )

        result = await graph.nodes["synthesize_report"].ainvoke(
            {
                "investigation": inv,
                "category": "latency",
                "needs_more_evidence": False,
            }
        )
        updated_inv: InvestigationState = result["investigation"]
        assert len(updated_inv.report_versions) == 2
        assert updated_inv.report_versions[0].version == 1
        assert updated_inv.report_versions[0].superseded is True
        assert updated_inv.report_versions[1].version == 2
        assert updated_inv.report_versions[1].superseded is False
        assert updated_inv.report is not None
        assert updated_inv.report.version == 2
        assert updated_inv.report.superseded is False

    async def test_tc_s7_10_providers_set_redacted_true(
        self,
        sample_incident: IncidentContext,
        mock_loki_payload: dict,
        mock_prometheus_payload: dict,
        mock_tempo_payload: dict,
    ) -> None:
        """TC-S7-10: LokiProvider, PrometheusProvider, and TempoProvider set redacted=True."""
        window = sample_incident.time_window
        providers_and_queries = [
            (
                LokiProvider(
                    "http://loki.test:3100",
                    client=httpx.AsyncClient(
                        transport=httpx.MockTransport(
                            lambda _req: httpx.Response(200, json=mock_loki_payload)
                        )
                    ),
                ),
                ProviderType.LOKI,
                '{service="checkout-api"}',
            ),
            (
                PrometheusProvider(
                    "http://prom.test:9090",
                    client=httpx.AsyncClient(
                        transport=httpx.MockTransport(
                            lambda _req: httpx.Response(200, json=mock_prometheus_payload)
                        )
                    ),
                ),
                ProviderType.PROMETHEUS,
                'up{service="checkout-api"}',
            ),
            (
                TempoProvider(
                    "http://tempo.test:3200",
                    client=httpx.AsyncClient(
                        transport=httpx.MockTransport(
                            lambda _req: httpx.Response(200, json=mock_tempo_payload)
                        )
                    ),
                ),
                ProviderType.TEMPO,
                'service.name="checkout-api"',
            ),
        ]

        for adapter, provider_type, expr in providers_and_queries:
            res = await adapter.query(
                ProviderQuery(
                    provider=provider_type,
                    service="checkout-api",
                    query_expr=expr,
                    start_time=window.start_time,
                    end_time=window.end_time,
                    limit=10,
                )
            )
            assert res.error is None
            assert len(res.items) >= 1
            assert all(item.redacted is True for item in res.items)
