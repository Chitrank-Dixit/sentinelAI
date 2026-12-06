"""Base protocol and shared HTTP helpers for observability providers."""

from typing import Any, Protocol, runtime_checkable

import httpx

from src.schemas.evidence import ProviderError, ProviderQuery, ProviderQueryResult, ProviderType


@runtime_checkable
class ObservabilityProvider(Protocol):
    """Unified read-only interface for observability backends."""

    provider_type: ProviderType

    async def query(self, query: ProviderQuery) -> ProviderQueryResult:
        """Execute a read-only telemetry query and return normalized evidence or an error."""
        ...

    async def health_check(self) -> bool:
        """Return True if the provider endpoint is reachable and healthy."""
        ...


def build_auth_headers(auth_header: str | None, auth_token: str | None) -> dict[str, str]:
    """Build HTTP authentication headers when configured."""
    if auth_token:
        header_name = auth_header or "Authorization"
        value = auth_token if auth_header else f"Bearer {auth_token}"
        return {header_name: value}
    return {}


async def fetch_provider_json(
    client: httpx.AsyncClient,
    provider_type: ProviderType,
    url: str,
    params: dict[str, Any],
    timeout_seconds: float,
    headers: dict[str, str] | None = None,
) -> tuple[dict[str, Any] | None, ProviderError | None]:
    """Execute an async HTTP GET and map transport/HTTP errors into ProviderError."""
    try:
        response = await client.get(
            url, params=params, headers=headers or {}, timeout=timeout_seconds
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            return None, ProviderError(
                provider=provider_type,
                error_code="INVALID_PAYLOAD",
                message="Expected JSON object from provider",
                retryable=False,
            )
        return payload, None
    except httpx.TimeoutException as exc:
        return None, ProviderError(
            provider=provider_type,
            error_code="TIMEOUT",
            message=f"Provider request timed out: {exc}",
            retryable=True,
        )
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        return None, ProviderError(
            provider=provider_type,
            error_code=f"HTTP_{status}",
            message=f"Provider returned HTTP {status}",
            retryable=status >= 500 or status == 429,
        )
    except httpx.HTTPError as exc:
        return None, ProviderError(
            provider=provider_type,
            error_code="TRANSPORT_ERROR",
            message=f"Provider transport error: {exc}",
            retryable=True,
        )
    except ValueError as exc:
        return None, ProviderError(
            provider=provider_type,
            error_code="INVALID_JSON",
            message=f"Failed to decode provider JSON: {exc}",
            retryable=False,
        )
