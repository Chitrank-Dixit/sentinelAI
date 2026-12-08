"""Base protocol and shared HTTP helpers for observability providers (SPEC-010)."""

import asyncio
import contextlib
import time
from typing import Any, Protocol, runtime_checkable

import httpx

from src.schemas.evidence import ProviderError, ProviderQuery, ProviderQueryResult, ProviderType
from src.url_guard import resolve_and_validate_provider_url, validate_provider_url

__all__ = [
    "ObservabilityProvider",
    "build_auth_headers",
    "fetch_provider_json",
    "validate_provider_url",
]

_RETRYABLE_STATUS_CODES = {429, 502, 503, 504}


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


def _retry_delay_seconds(
    attempt: int, retry_after_header: str | None, remaining_seconds: float
) -> float:
    delay = 0.5 * (2**attempt)
    if retry_after_header is not None:
        with contextlib.suppress(ValueError):
            delay = min(float(retry_after_header), 5.0)
    return max(0.0, min(delay, 5.0, max(0.0, remaining_seconds - 0.05)))


async def fetch_provider_json(
    client: httpx.AsyncClient,
    provider_type: ProviderType,
    url: str,
    params: dict[str, Any],
    timeout_seconds: float,
    headers: dict[str, str] | None = None,
    *,
    max_response_bytes: int = 5_242_880,
    max_retries: int = 2,
) -> tuple[dict[str, Any] | None, ProviderError | None]:
    """Execute a bounded, SSRF-safe HTTP GET with retries on transient errors."""
    try:
        await asyncio.to_thread(resolve_and_validate_provider_url, url)
    except ValueError as exc:
        return None, ProviderError(
            provider=provider_type,
            error_code="SSRF_BLOCKED",
            message=str(exc),
            retryable=False,
        )

    deadline = time.monotonic() + timeout_seconds
    last_error: ProviderError | None = None

    for attempt in range(max_retries + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None, last_error or ProviderError(
                provider=provider_type,
                error_code="TIMEOUT",
                message="Provider request deadline exceeded",
                retryable=True,
            )

        retry_after: str | None = None
        try:
            response = await client.get(
                url,
                params=params,
                headers=headers or {},
                timeout=remaining,
                follow_redirects=False,
            )
            if 300 <= response.status_code < 400:
                return None, ProviderError(
                    provider=provider_type,
                    error_code="REDIRECT_BLOCKED",
                    message=f"Provider redirect HTTP {response.status_code} rejected",
                    retryable=False,
                )

            content_length = response.headers.get("Content-Length")
            if content_length is not None:
                try:
                    if int(content_length) > max_response_bytes:
                        return None, ProviderError(
                            provider=provider_type,
                            error_code="RESPONSE_TOO_LARGE",
                            message=f"Provider response exceeds {max_response_bytes} bytes",
                            retryable=False,
                        )
                except ValueError:
                    pass

            if len(response.content) > max_response_bytes:
                return None, ProviderError(
                    provider=provider_type,
                    error_code="RESPONSE_TOO_LARGE",
                    message=f"Provider response exceeds {max_response_bytes} bytes",
                    retryable=False,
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
            last_error = ProviderError(
                provider=provider_type,
                error_code="TIMEOUT",
                message=f"Provider request timed out: {exc}",
                retryable=True,
            )
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            retryable = status in _RETRYABLE_STATUS_CODES
            retry_after = exc.response.headers.get("Retry-After")
            last_error = ProviderError(
                provider=provider_type,
                error_code=f"HTTP_{status}",
                message=f"Provider returned HTTP {status}",
                retryable=retryable,
            )
            if not retryable:
                return None, last_error
        except httpx.HTTPError as exc:
            last_error = ProviderError(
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

        if attempt < max_retries:
            delay = _retry_delay_seconds(attempt, retry_after, deadline - time.monotonic())
            if delay > 0:
                await asyncio.sleep(delay)

    return None, last_error
