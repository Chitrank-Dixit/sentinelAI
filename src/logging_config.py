"""Structured JSON logging with correlation, trace context, and secret redaction (SPEC-014 §6)."""

import json
import logging
import re
from contextvars import ContextVar, Token

from opentelemetry import trace

_CORRELATION_ID: ContextVar[str] = ContextVar("correlation_id", default="-")
_REQUEST_ID: ContextVar[str | None] = ContextVar("request_id", default=None)
_INCIDENT_ID: ContextVar[str | None] = ContextVar("incident_id", default=None)
_INVESTIGATION_ID: ContextVar[str | None] = ContextVar("investigation_id", default=None)

_SERVICE_META: dict[str, str] = {
    "service.name": "sentinelai-engine",
    "service.version": "0.2.0",
    "environment": "development",
}

_LOG_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), r"\1[REDACTED]"),
    (
        re.compile(
            r"((?:api[_-]?key|token|secret|password|auth|access_token)\s*[=:]\s*)[^\s,;\"'&]+",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
    (re.compile(r"(https?://)([^/@:\s]+):([^/@\s]+)@"), r"\1[REDACTED]:[REDACTED]@"),
)


def set_correlation_id(correlation_id: str) -> Token[str]:
    """Bind a correlation ID to the current async execution context."""
    return _CORRELATION_ID.set(correlation_id)


def reset_correlation_id(token: Token[str]) -> None:
    """Restore the previous correlation ID."""
    _CORRELATION_ID.reset(token)


def get_correlation_id() -> str:
    """Return the active correlation ID."""
    return _CORRELATION_ID.get()


def set_log_context(
    *,
    request_id: str | None = None,
    incident_id: str | None = None,
    investigation_id: str | None = None,
) -> dict[str, Token[str | None]]:
    """Bind optional request, incident, and investigation IDs into ContextVars."""
    tokens: dict[str, Token[str | None]] = {}
    if request_id is not None:
        tokens["request_id"] = _REQUEST_ID.set(request_id)
    if incident_id is not None:
        tokens["incident_id"] = _INCIDENT_ID.set(incident_id)
    if investigation_id is not None:
        tokens["investigation_id"] = _INVESTIGATION_ID.set(investigation_id)
    return tokens


def reset_log_context(tokens: dict[str, Token[str | None]]) -> None:
    """Restore previously bound log ContextVars."""
    if "request_id" in tokens:
        _REQUEST_ID.reset(tokens["request_id"])
    if "incident_id" in tokens:
        _INCIDENT_ID.reset(tokens["incident_id"])
    if "investigation_id" in tokens:
        _INVESTIGATION_ID.reset(tokens["investigation_id"])


def redact_log_message(message: str) -> str:
    """Scrub secret tokens, query-param credentials, and passwords from log messages."""
    result = message
    for pattern, replacement in _LOG_SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


class SecretRedactingFilter(logging.Filter):
    """Logging filter that scrubs secrets and attaches correlation/trace metadata."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = get_correlation_id()
        record.request_id = _REQUEST_ID.get()
        record.incident_id = _INCIDENT_ID.get()
        record.investigation_id = _INVESTIGATION_ID.get()
        span = trace.get_current_span()
        ctx = span.get_span_context() if span is not None else None
        if ctx is not None and ctx.is_valid:
            record.trace_id = f"{ctx.trace_id:032x}"
            record.span_id = f"{ctx.span_id:016x}"
        else:
            record.trace_id = None
            record.span_id = None
        if isinstance(record.msg, str):
            record.msg = redact_log_message(record.msg)
        return True


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line JSON for container observability (SPEC-014 §6.1)."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "service.name": _SERVICE_META["service.name"],
            "service.version": _SERVICE_META["service.version"],
            "environment": _SERVICE_META["environment"],
            "correlation_id": getattr(record, "correlation_id", "-"),
            "message": redact_log_message(record.getMessage()),
        }
        for field in (
            "request_id",
            "trace_id",
            "span_id",
            "incident_id",
            "investigation_id",
        ):
            val = getattr(record, field, None)
            if val is not None:
                payload[field] = val

        if record.exc_info:
            payload["exception"] = redact_log_message(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(
    level: str = "INFO",
    *,
    service_name: str = "sentinelai-engine",
    service_version: str = "0.2.0",
    environment: str = "development",
) -> None:
    """Configure root logger with JSON formatting, service metadata, and secret redaction."""
    _SERVICE_META["service.name"] = service_name
    _SERVICE_META["service.version"] = service_version
    _SERVICE_META["environment"] = environment

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    handler.addFilter(SecretRedactingFilter())
    root.handlers = [handler]
