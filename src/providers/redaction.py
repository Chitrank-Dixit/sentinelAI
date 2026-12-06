"""Telemetry and prompt secret/PII redaction utilities (SPEC-002 SR-009, OPS-011)."""

import re

_DEFAULT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), r"\1[REDACTED]"),
    (
        re.compile(
            r"((?:api[_-]?key|token|secret|password|authorization)\s*[=:]\s*)[^\s,;\"']+",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
)


def redact_text(text: str, extra_patterns: list[str] | None = None) -> str:
    """Scrub sensitive tokens, credentials, and emails from untrusted telemetry."""
    cleaned = text
    for pattern, replacement in _DEFAULT_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    if extra_patterns:
        for raw in extra_patterns:
            cleaned = re.sub(raw, "[REDACTED]", cleaned)
    return cleaned
