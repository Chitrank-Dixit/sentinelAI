"""Runtime execution guardrails, state transition validation, and cancellation."""

import asyncio
import time

from src.config import ExecutionLimits
from src.schemas.incident import INCIDENT_TRANSITIONS, IncidentStatus
from src.schemas.investigation import INVESTIGATION_TRANSITIONS, InvestigationStatus


class BudgetExhaustedError(Exception):
    """Raised when an investigation exceeds its configured execution budget."""


class InvestigationCancelledError(Exception):
    """Raised when an investigation is cooperatively cancelled."""


class InvalidTransitionError(ValueError):
    """Raised when an entity attempts an invalid lifecycle state transition."""


def validate_incident_transition(current: IncidentStatus, target: IncidentStatus) -> None:
    """Enforce valid IncidentStatus transitions (SPEC-002 FR-021)."""
    allowed = INCIDENT_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise InvalidTransitionError(
            f"Invalid incident transition from '{current.value}' to '{target.value}'"
        )


def validate_investigation_transition(
    current: InvestigationStatus, target: InvestigationStatus
) -> None:
    """Enforce valid InvestigationStatus transitions (SPEC-002 FR-091)."""
    allowed = INVESTIGATION_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise InvalidTransitionError(
            f"Invalid investigation transition from '{current.value}' to '{target.value}'"
        )


class ExecutionBudgetTracker:
    """Tracks wall-clock duration, iterations, tool calls, and evidence caps."""

    def __init__(
        self,
        limits: ExecutionLimits,
        cancel_event: asyncio.Event | None = None,
        initial_iterations: int = 0,
        initial_tool_calls: int = 0,
        initial_evidence_count: int = 0,
    ) -> None:
        self._limits = limits
        self._cancel_event = cancel_event or asyncio.Event()
        self._started_at = time.monotonic()
        self.iterations = initial_iterations
        self.tool_calls = initial_tool_calls
        self.evidence_count = initial_evidence_count
        self.notes: list[str] = []

    @property
    def limits(self) -> ExecutionLimits:
        return self._limits

    def elapsed_seconds(self) -> float:
        return time.monotonic() - self._started_at

    def check_cancelled(self) -> None:
        if self._cancel_event.is_set():
            raise InvestigationCancelledError("Investigation was cancelled by request")

    def check_duration(self) -> bool:
        """Return True if within wall-clock budget, False if expired."""
        if self.elapsed_seconds() >= self._limits.max_duration_seconds:
            msg = f"Wall-clock duration limit ({self._limits.max_duration_seconds}s) reached."
            if msg not in self.notes:
                self.notes.append(msg)
            return False
        return True

    def can_iterate(self) -> bool:
        """Check whether another investigation iteration is permitted."""
        self.check_cancelled()
        if not self.check_duration():
            return False
        if self.iterations >= self._limits.max_iterations:
            msg = f"Maximum iterations ({self._limits.max_iterations}) reached."
            if msg not in self.notes:
                self.notes.append(msg)
            return False
        return True

    def record_iteration(self) -> int:
        self.iterations += 1
        return self.iterations

    def remaining_tool_calls(self) -> int:
        return max(0, self._limits.max_tool_calls - self.tool_calls)

    def consume_tool_calls(self, count: int) -> int:
        """Consume up to `count` tool calls within budget and return allowed count."""
        allowed = min(count, self.remaining_tool_calls())
        self.tool_calls += allowed
        if allowed < count:
            msg = f"Maximum tool calls ({self._limits.max_tool_calls}) reached."
            if msg not in self.notes:
                self.notes.append(msg)
        return allowed

    def remaining_evidence_capacity(self) -> int:
        return max(0, self._limits.max_evidence_items - self.evidence_count)

    def record_evidence(self, added_count: int) -> None:
        self.evidence_count += added_count
        if self.evidence_count >= self._limits.max_evidence_items:
            msg = f"Maximum evidence volume ({self._limits.max_evidence_items}) reached."
            if msg not in self.notes:
                self.notes.append(msg)
