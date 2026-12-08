"""Contract, DeploymentAdapter, and performance bound tests (SPEC-012)."""

import asyncio
import gc
import json
import time
import tracemalloc
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from src.config import AppConfig, ExecutionLimits
from src.eval.runner import evaluate_scenario
from src.eval.scenarios import get_builtin_scenarios
from src.llm.client import DeterministicMockModelClient
from src.main import create_app
from src.persistence.memory import InMemoryStoreBundle
from src.providers.base import fetch_provider_json
from src.providers.deployments import DeploymentAdapter
from src.providers.registry import ProviderRegistry
from src.schemas.deployment import DeploymentEvent
from src.schemas.evaluation import (
    EvaluationAggregateMetrics,
    EvaluationMetrics,
    EvaluationReport,
    EvaluationResult,
    EvaluationRunConfig,
    FailureCategory,
)
from src.schemas.evidence import EvidenceSourceType, ProviderQuery, ProviderType
from src.schemas.incident import CreateInvestigationRequest, IncidentContext


@pytest.mark.unit
class TestSpec012ContractsAndDeploymentAdapter:
    """TEST-AC-005, TEST-AC-006, MIN-002, OBS-AC-023: Contract & DeploymentAdapter tests."""

    def test_evaluation_result_and_report_json_round_trip(self) -> None:
        """TEST-AC-005: EvaluationResult and EvaluationReport serialize and deserialize cleanly."""
        res = EvaluationResult(
            scenario_id="scen-contract-001",
            investigation_id="eval-scen-contract-001",
            passed=True,
            failure_category=FailureCategory.NONE,
            metrics=EvaluationMetrics(
                evidence_recall=1.0,
                evidence_precision=1.0,
                keyword_match_ratio=1.0,
                root_cause_accuracy=1.0,
                unsupported_claim_rate=0.0,
                valid_evidence_reference_rate=1.0,
                status_matched=True,
                inconclusive_matched=True,
                duration_seconds=0.012,
                total_tokens=420,
            ),
        )
        res_round = EvaluationResult.model_validate_json(res.model_dump_json())
        assert res_round == res

        report = EvaluationReport(
            run_id="eval-contract-run",
            git_commit="abc1234",
            config=EvaluationRunConfig(profile="profile_a"),
            aggregate=EvaluationAggregateMetrics(
                total_scenarios=1,
                completed_runs=1,
                passed_scenarios=1,
                inconclusive_scenarios=0,
                inconclusive_passed=0,
                root_cause_accuracy_avg=1.0,
                evidence_precision_avg=1.0,
                evidence_recall_avg=1.0,
                unsupported_claim_rate_avg=0.0,
                valid_evidence_reference_rate_avg=1.0,
                completion_rate=1.0,
                inconclusive_handling_rate=1.0,
                total_duration_seconds=0.012,
                total_tokens=420,
            ),
            results=[res],
            gate_passed=True,
        )
        report_round = EvaluationReport.model_validate_json(report.model_dump_json())
        assert report_round == report

        baseline_path = Path("tests/evaluation/baselines/v1.0.0-mock-baseline.json")
        baseline = EvaluationReport.model_validate_json(baseline_path.read_text(encoding="utf-8"))
        assert baseline.gate_passed is True
        assert baseline.aggregate.total_scenarios >= 15

    def test_openapi_schema_generation_on_create_app(self) -> None:
        """TEST-AC-006: create_app() produces a valid OpenAPI 3.x schema with core routes."""
        app = create_app(config=AppConfig())
        schema = app.openapi()
        assert schema["openapi"].startswith("3.")
        assert "paths" in schema
        paths = schema["paths"]
        assert "/api/v1/evaluations/runs" in paths
        assert "/api/v1/evaluations/scenarios" in paths
        assert "/api/v1/auth/login" in paths
        assert "/api/v1/deployments" in paths
        assert "/api/v1/investigations" in paths
        # Ensure entire schema is JSON-serializable
        encoded = json.dumps(schema)
        assert len(encoded) > 1000

    async def test_deployment_adapter_success_and_truncation(self) -> None:
        """MIN-002, OBS-AC-023: DeploymentAdapter returns redacted items and sets truncated."""
        stores = InMemoryStoreBundle()
        t0 = datetime(2026, 12, 5, 17, 0, tzinfo=UTC)
        await stores.deployments.save(
            DeploymentEvent(
                deployment_id="dep-001",
                service="checkout-api",
                version="v2.4.1",
                environment="production",
                source="github-actions",
                deployed_at=t0 + timedelta(minutes=5),
            )
        )
        await stores.deployments.save(
            DeploymentEvent(
                deployment_id="dep-002",
                service="checkout-api",
                version="v2.4.2",
                environment="production",
                source="github-actions",
                deployed_at=t0 + timedelta(minutes=10),
            )
        )

        adapter = DeploymentAdapter(stores.deployments)
        assert await adapter.health_check() is True

        query = ProviderQuery(
            provider=ProviderType.DEPLOYMENT,
            service="checkout-api",
            query_expr="service=checkout-api",
            start_time=t0,
            end_time=t0 + timedelta(minutes=30),
            limit=1,
        )
        result = await adapter.query(query)
        assert result.error is None
        assert result.truncated is True
        assert len(result.items) == 1
        item = result.items[0]
        assert item.source_type == EvidenceSourceType.DEPLOYMENT
        assert item.redacted is True
        assert item.provenance.provider == ProviderType.DEPLOYMENT
        assert item.attributes.get("service", item.service) == "checkout-api"

    async def test_deployment_adapter_empty_result_limitations(self) -> None:
        """OBS-AC-023: Empty deployment window returns limitations note."""
        stores = InMemoryStoreBundle()
        adapter = DeploymentAdapter(stores.deployments)
        t0 = datetime(2026, 12, 5, 17, 0, tzinfo=UTC)
        result = await adapter.query(
            ProviderQuery(
                provider=ProviderType.DEPLOYMENT,
                service="checkout-api",
                query_expr="service=checkout-api",
                start_time=t0,
                end_time=t0 + timedelta(minutes=15),
            )
        )
        assert result.error is None
        assert result.items == []
        assert result.truncated is False
        assert any("No recorded deployment found in window" in lim for lim in result.limitations)

    async def test_deployment_adapter_invalid_time_range_and_store_error(self) -> None:
        """DeploymentAdapter handles invalid time ranges and backing store errors."""
        stores = InMemoryStoreBundle()
        adapter = DeploymentAdapter(stores.deployments)
        t0 = datetime(2026, 12, 5, 17, 0, tzinfo=UTC)

        bad_range = await adapter.query(
            ProviderQuery(
                provider=ProviderType.DEPLOYMENT,
                service="checkout-api",
                query_expr="service=checkout-api",
                start_time=t0,
                end_time=t0,
            )
        )
        assert bad_range.error is not None
        assert bad_range.error.error_code == "INVALID_TIME_RANGE"
        assert bad_range.error.retryable is False

        failing_store = MagicMock()
        failing_store.list_filtered = AsyncMock(side_effect=RuntimeError("db connection lost"))
        failing_adapter = DeploymentAdapter(failing_store)
        assert await failing_adapter.health_check() is False
        err_res = await failing_adapter.query(
            ProviderQuery(
                provider=ProviderType.DEPLOYMENT,
                service="checkout-api",
                query_expr="service=checkout-api",
                start_time=t0,
                end_time=t0 + timedelta(minutes=10),
            )
        )
        assert err_res.error is not None
        assert err_res.error.error_code == "DEPLOYMENT_STORE_ERROR"
        assert err_res.error.retryable is True


@pytest.mark.unit
class TestSpec012PerformanceBounds:
    """TEST-AC-022, MAJ-005: Concurrency, 5 MiB cap, p95 latency, and bounded memory."""

    async def test_ten_concurrent_sse_streams(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        sample_incident: IncidentContext,
    ) -> None:
        """SPEC-008 v1.1 §14.4: 10 concurrent SSE streams complete cleanly without blocking."""
        app = create_app(
            config=AppConfig(limits=ExecutionLimits()),
            stores=store_bundle,
            providers=mock_provider_registry,
            model=mock_model,
        )
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client,
        ):
            req = CreateInvestigationRequest(
                incident=sample_incident,
                investigation_id="inv-sse-concurrent-10",
            )
            create_resp = await client.post("/v1/investigations", json=req.model_dump(mode="json"))
            assert create_resp.status_code == 202

            # Wait for completion so SSE stream delivers snapshot and closes deterministically
            for _ in range(100):
                st = await client.get("/v1/investigations/inv-sse-concurrent-10")
                if st.json()["status"] == "completed":
                    break
                await asyncio.sleep(0.01)

            async def _consume_sse(idx: int) -> str:
                async with client.stream(
                    "GET", f"/api/v1/investigations/inv-sse-concurrent-10/events?stream={idx}"
                ) as resp:
                    assert resp.status_code == 200
                    chunks: list[str] = []
                    async for line in resp.aiter_lines():
                        chunks.append(line)
                    return "\n".join(chunks)

            outputs = await asyncio.gather(*(_consume_sse(i) for i in range(10)))
            assert len(outputs) == 10
            assert all("event:" in out and "data:" in out for out in outputs)

    async def test_five_mib_provider_response_cap(self) -> None:
        """SPEC-010 v1.1 §14.1: Reject provider responses exceeding 5 MiB (5,242,880 bytes)."""
        cap = 5_242_880

        def _handler_header(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Length": str(cap + 1)},
                content=b"{}",
            )

        def _handler_body(request: httpx.Request) -> httpx.Response:
            oversized = b'{"data": "' + (b"a" * (cap + 100)) + b'"}'
            return httpx.Response(200, content=oversized)

        with patch("src.providers.base.resolve_and_validate_provider_url", return_value=None):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(_handler_header)
            ) as client_hdr:
                payload, err = await fetch_provider_json(
                    client_hdr,
                    ProviderType.LOKI,
                    "http://loki.test:3100/loki/api/v1/query_range",
                    params={},
                    timeout_seconds=5.0,
                )
                assert payload is None
                assert err is not None
                assert err.error_code == "RESPONSE_TOO_LARGE"
                assert err.retryable is False

            async with httpx.AsyncClient(
                transport=httpx.MockTransport(_handler_body)
            ) as client_body:
                payload, err = await fetch_provider_json(
                    client_body,
                    ProviderType.PROMETHEUS,
                    "http://prom.test:9090/api/v1/query_range",
                    params={},
                    timeout_seconds=5.0,
                )
                assert payload is None
                assert err is not None
                assert err.error_code == "RESPONSE_TOO_LARGE"
                assert err.retryable is False

    async def test_local_api_p95_latency_under_500ms(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
    ) -> None:
        """Local ASGI API p95 latency stays well under 500 ms."""
        app = create_app(
            config=AppConfig(),
            stores=store_bundle,
            providers=mock_provider_registry,
            model=mock_model,
        )
        latencies_ms: list[float] = []
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client,
        ):
            for _ in range(20):
                t0 = time.perf_counter()
                resp = await client.get("/health")
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                assert resp.status_code == 200

        sorted_lat = sorted(latencies_ms)
        p95 = sorted_lat[int(0.95 * len(sorted_lat)) - 1]
        assert p95 < 500.0, f"p95 latency {p95:.2f} ms exceeded 500 ms"

    async def test_bounded_memory_growth_across_sequential_investigations(self) -> None:
        """MAJ-005: tracemalloc net memory growth stays bounded across N=10 sequential runs."""
        scenario = get_builtin_scenarios()[0]

        # Warm up imports / caches before measuring
        await evaluate_scenario(scenario)
        gc.collect()

        tracemalloc.start()
        snap_before = tracemalloc.take_snapshot()
        try:
            for _ in range(10):
                res = await evaluate_scenario(scenario)
                assert res.passed is True
            gc.collect()
            snap_after = tracemalloc.take_snapshot()
        finally:
            tracemalloc.stop()

        diffs = snap_after.compare_to(snap_before, "lineno")
        net_growth_bytes = sum(stat.size_diff for stat in diffs if stat.size_diff > 0)
        # 10 MiB generous upper bound for 10 in-memory mock investigations
        assert net_growth_bytes < 10 * 1024 * 1024, (
            f"Memory growth {net_growth_bytes / (1024 * 1024):.2f} MiB exceeded 10 MiB"
        )
