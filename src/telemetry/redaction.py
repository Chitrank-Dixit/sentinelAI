"""Secret and URL query-parameter redaction for OpenTelemetry spans and logs (SPEC-014 §6.4, §8.4)."""

import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from opentelemetry.context import Context
from opentelemetry.sdk.trace import ReadableSpan, Span, SpanProcessor

from src.logging_config import redact_log_message

_SENSITIVE_ATTR_KEYS = frozenset(
    {
        "authorization",
        "cookie",
        "set-cookie",
        "password",
        "passwd",
        "secret",
        "token",
        "access_token",
        "refresh_token",
        "api_key",
        "apikey",
        "x-api-key",
        "credentials",
        "prompt",
        "completion",
    }
)

_SENSITIVE_QUERY_KEYS = frozenset(
    {
        "token",
        "api_key",
        "apikey",
        "secret",
        "password",
        "passwd",
        "auth",
        "key",
        "access_token",
        "refresh_token",
    }
)

_URL_ATTR_KEYS = frozenset({"url.full", "http.url", "http.target", "url.query"})
_USERINFO_RE = re.compile(r"(https?://)([^/@:\s]+):([^/@\s]+)@")


def scrub_url_secrets(url: str) -> str:
    """Redact userinfo credentials and sensitive query parameters from a URL string."""
    scrubbed = _USERINFO_RE.sub(r"\1[REDACTED]:[REDACTED]@", url)
    try:
        parsed = urlparse(scrubbed)
    except ValueError:
        return redact_log_message(scrubbed)

    if not parsed.query:
        return scrubbed

    params = parse_qsl(parsed.query, keep_blank_values=True)
    redacted_params: list[tuple[str, str]] = []
    changed = False
    for k, v in params:
        if k.lower() in _SENSITIVE_QUERY_KEYS:
            redacted_params.append((k, "[REDACTED]"))
            changed = True
        else:
            redacted_params.append((k, v))

    if not changed:
        return scrubbed

    new_query = urlencode(redacted_params, doseq=True)
    return urlunparse(parsed._replace(query=new_query))


def sanitize_attribute_value(key: str, value: Any) -> Any:
    """Sanitize a span/log attribute value based on key sensitivity and URL patterns."""
    lower_key = key.lower()
    if any(sensitive in lower_key for sensitive in _SENSITIVE_ATTR_KEYS):
        return "[REDACTED]"
    if isinstance(value, str):
        if lower_key in _URL_ATTR_KEYS or "://" in value or "?" in value:
            return redact_log_message(scrub_url_secrets(value))
        return redact_log_message(value)
    return value


class RedactingSpanProcessor(SpanProcessor):
    """OTel SpanProcessor that scrubs secrets and URL tokens before batching/export."""

    def on_start(self, span: Span, parent_context: Context | None = None) -> None:
        if not span.is_recording():
            return
        attrs = getattr(span, "attributes", None)
        if not attrs:
            return
        for key, value in list(attrs.items()):
            sanitized = sanitize_attribute_value(key, value)
            if sanitized != value:
                span.set_attribute(key, sanitized)

    def on_end(self, span: ReadableSpan) -> None:
        return

    def shutdown(self) -> None:
        return

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True
