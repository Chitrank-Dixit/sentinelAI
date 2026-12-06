"""Structured JSON logging with correlation ID propagation and secret redaction."""

import json
import logging
import re
from contextvars import ContextVar, Token

_CORRELATION_ID: ContextVar[str] = ContextVar("correlation_id", default="-")

_LOG_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), r"\1[REDACTED]"),
    (
        re.compile(
            r"((?:api[_-]?key|token|secret|password)\s*[=:]\s*)[^\s,;\"']+",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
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


def redact_log_message(message: str) -> str:
    """Scrub secret tokens and credentials from log messages (OPS-011)."""
    result = message
    for pattern, replacement in _LOG_SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


class SecretRedactingFilter(logging.Filter):
    """Logging filter that scrubs secrets and attaches correlation_id."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = get_correlation_id()
        if isinstance(record.msg, str):
            record.msg = redact_log_message(record.msg)
        return True


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line JSON for container observability (OPS-002)."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "correlation_id": getattr(record, "correlation_id", "-"),
            "message": redact_log_message(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger with JSON formatting and secret redaction."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    handler.addFilter(SecretRedactingFilter())
    root.handlers = [handler]
