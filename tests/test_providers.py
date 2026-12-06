"""Unit tests for Grafana LGTM observability providers and ProviderRegistry."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from src.providers.loki import LokiProvider
from src.providers.prometheus import PrometheusProvider
from src.providers.redaction import redact_text
from src.providers.registry import ProviderRegistry
from src.providers.tempo import TempoProvider
from src.schemas.evidence import EvidenceSourceType, ProviderQuery, ProviderType


def _make_query(
    provider: ProviderType, expr: str = '{service="checkout-api"}', limit: int = 50
) -> ProviderQuery:
    start = datetime(2026, 1, 15, 10, 0, 0, tzinfo=UTC)
    return ProviderQuery(
        provider=provider,
        service="checkout-api",
        query_expr=expr,
        start_time=start,
        end_time=start + timedelta(minutes=15),
        limit=limit,
    )


@pytest.mark.unit
class TestProvidersWithMockTransport:
    """Test Loki, Prometheus, Tempo adapters using httpx.MockTransport."""

    async def test_loki_query_success_and_sanitization(self) -> None:
        payload = {
            "status": "success",
            "data": {
                "result": [
                    {
                        "stream": {"service": "checkout-api", "env": "prod"},
                        "values": [
                            ["1768471500000000000", "ERROR\x00 db timeout"],
                            ["1768471560000000000", "WARN retrying"],
                        ],
                    }
                ]
            },
        }
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
        )
        provider = LokiProvider("http://loki.local:3100", client=client)
        res = await provider.query(_make_query(ProviderType.LOKI))

        assert res.error is None
        assert res.truncated is False
        assert len(res.items) == 2
        assert res.items[0].source_type == EvidenceSourceType.LOG
        assert res.items[0].snippet == "ERROR db timeout"
        assert res.items[0].provenance.provider == ProviderType.LOKI

    async def test_loki_query_respects_limit_and_sets_truncated(self) -> None:
        payload = {
            "data": {
                "result": [
                    {
                        "stream": {"service": "checkout-api"},
                        "values": [
                            ["1768471500000000000", "line 1"],
                            ["1768471560000000000", "line 2"],
                        ],
                    }
                ]
            }
        }
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
        )
        provider = LokiProvider("http://loki.local:3100", client=client)
        res = await provider.query(_make_query(ProviderType.LOKI, limit=1))

        assert len(res.items) == 1
        assert res.truncated is True

    async def test_prometheus_query_success(self, mock_prometheus_payload: dict) -> None:
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json=mock_prometheus_payload)
            )
        )
        provider = PrometheusProvider("http://prom.local:9090", client=client)
        res = await provider.query(
            _make_query(ProviderType.PROMETHEUS, expr='up{service="checkout-api"}')
        )

        assert res.error is None
        assert len(res.items) == 1
        assert res.items[0].source_type == EvidenceSourceType.METRIC
        assert "up" in res.items[0].summary
        assert res.items[0].provenance.provider == ProviderType.PROMETHEUS

    async def test_tempo_query_success(self, mock_tempo_payload: dict) -> None:
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json=mock_tempo_payload))
        )
        provider = TempoProvider("http://tempo.local:3200", client=client)
        res = await provider.query(
            _make_query(ProviderType.TEMPO, expr='service.name="checkout-api"')
        )

        assert res.error is None
        assert len(res.items) == 1
        assert res.items[0].source_type == EvidenceSourceType.TRACE
        assert res.items[0].evidence_id == "tempo-abc123def4567890"
        assert res.items[0].attributes["duration_ms"] == "3240"

    async def test_provider_health_checks(self) -> None:
        ok_client = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: httpx.Response(200, text="ok"))
        )
        fail_client = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: httpx.Response(503, text="unavailable"))
        )
        assert await LokiProvider("http://loki.local:3100", client=ok_client).health_check() is True
        assert (
            await PrometheusProvider("http://prom.local:9090", client=fail_client).health_check()
            is False
        )
        assert (
            await TempoProvider("http://tempo.local:3200", client=ok_client).health_check() is True
        )


@pytest.mark.unit
class TestProviderFailureIsolation:
    """TC-05: Partial provider failure (503 / timeout) isolated in ProviderRegistry."""

    async def test_loki_503_while_prometheus_succeeds(self, mock_prometheus_payload: dict) -> None:
        loki_client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(503, text="Service Unavailable")
            )
        )
        prom_client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json=mock_prometheus_payload)
            )
        )

        registry = ProviderRegistry()
        registry.register(LokiProvider("http://loki.local:3100", client=loki_client))
        registry.register(PrometheusProvider("http://prom.local:9090", client=prom_client))

        results = await registry.query_all(
            [
                _make_query(ProviderType.LOKI),
                _make_query(ProviderType.PROMETHEUS, expr='up{service="checkout-api"}'),
            ]
        )

        by_provider = {r.provider: r for r in results}
        assert by_provider[ProviderType.LOKI].error is not None
        assert by_provider[ProviderType.LOKI].error.error_code == "HTTP_503"
        assert by_provider[ProviderType.LOKI].error.retryable is True
        assert by_provider[ProviderType.LOKI].items == []

        assert by_provider[ProviderType.PROMETHEUS].error is None
        assert len(by_provider[ProviderType.PROMETHEUS].items) == 1

    async def test_loki_timeout_while_prometheus_succeeds(
        self, mock_prometheus_payload: dict
    ) -> None:
        def timeout_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("Timed out reading from Loki", request=request)

        loki_client = httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler))
        prom_client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json=mock_prometheus_payload)
            )
        )

        registry = ProviderRegistry()
        registry.register(LokiProvider("http://loki.local:3100", client=loki_client))
        registry.register(PrometheusProvider("http://prom.local:9090", client=prom_client))

        results = await registry.query_all(
            [
                _make_query(ProviderType.LOKI),
                _make_query(ProviderType.PROMETHEUS, expr='up{service="checkout-api"}'),
            ]
        )

        by_provider = {r.provider: r for r in results}
        assert by_provider[ProviderType.LOKI].error is not None
        assert by_provider[ProviderType.LOKI].error.error_code == "TIMEOUT"
        assert by_provider[ProviderType.LOKI].error.retryable is True
        assert by_provider[ProviderType.PROMETHEUS].error is None
        assert len(by_provider[ProviderType.PROMETHEUS].items) == 1

    async def test_unconfigured_provider_returns_structured_error(self) -> None:
        registry = ProviderRegistry()
        results = await registry.query_all([_make_query(ProviderType.TEMPO)])
        assert len(results) == 1
        assert results[0].error is not None
        assert results[0].error.error_code == "PROVIDER_NOT_CONFIGURED"
        assert results[0].error.retryable is False

    def test_redact_text_scrubs_bearer_secrets_and_emails(self) -> None:
        """TC-15: Secret & PII redaction scrubs Bearer tokens, API keys, and emails."""
        raw = (
            "token=Bearer eyJhbGciOiJIUzI1NiJ9.secret.sig "
            "Bearer abc.def.ghi "
            "api_key=sk-live-123456 user=alice@example.com"
        )
        redacted = redact_text(raw)
        assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
        assert "abc.def.ghi" not in redacted
        assert "Bearer [REDACTED]" in redacted
        assert "sk-live-123456" not in redacted
        assert "api_key=[REDACTED]" in redacted
        assert "alice@example.com" not in redacted
        assert "[REDACTED_EMAIL]" in redacted

    async def test_loki_query_redacts_secrets_in_log_lines(self) -> None:
        """TC-15: LokiProvider applies secret redaction to ingested log snippets."""
        payload = {
            "status": "success",
            "data": {
                "resultType": "streams",
                "result": [
                    {
                        "stream": {"service": "checkout-api"},
                        "values": [
                            [
                                "1768471500000000000",
                                "ERROR auth failed header Bearer super-secret-jwt-token",
                            ]
                        ],
                    }
                ],
            },
        }
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json=payload))
        )
        loki = LokiProvider("http://loki.local:3100", client=client)
        result = await loki.query(_make_query(ProviderType.LOKI))
        assert result.error is None
        assert len(result.items) == 1
        assert "super-secret-jwt-token" not in result.items[0].snippet
        assert "Bearer [REDACTED]" in result.items[0].snippet
