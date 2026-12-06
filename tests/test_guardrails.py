"""Unit tests for ExecutionBudgetTracker and cooperative cancellation guardrails."""

import asyncio
from unittest.mock import patch

import pytest

from src.config import ExecutionLimits
from src.engine.guardrails import ExecutionBudgetTracker, InvestigationCancelledError


@pytest.mark.unit
class TestExecutionBudgetTracker:
    """TC-06 & TC-07: Budget exhaustion, duration timeout, and cancellation."""

    def test_iteration_budget_exhaustion_records_note(self) -> None:
        limits = ExecutionLimits(max_iterations=2, max_tool_calls=10, max_duration_seconds=60.0)
        tracker = ExecutionBudgetTracker(limits=limits)

        assert tracker.can_iterate() is True
        tracker.record_iteration()
        assert tracker.can_iterate() is True
        tracker.record_iteration()
        assert tracker.can_iterate() is False
        assert any("Maximum iterations (2) reached." in note for note in tracker.notes)

    def test_tool_call_budget_exhaustion_clamps_and_records_note(self) -> None:
        limits = ExecutionLimits(max_iterations=5, max_tool_calls=3, max_duration_seconds=60.0)
        tracker = ExecutionBudgetTracker(limits=limits)

        assert tracker.consume_tool_calls(2) == 2
        assert tracker.remaining_tool_calls() == 1
        assert tracker.consume_tool_calls(5) == 1
        assert tracker.remaining_tool_calls() == 0
        assert any("Maximum tool calls (3) reached." in note for note in tracker.notes)

    def test_evidence_volume_cap_records_note(self) -> None:
        limits = ExecutionLimits(max_evidence_items=4)
        tracker = ExecutionBudgetTracker(limits=limits)

        assert tracker.remaining_evidence_capacity() == 4
        tracker.record_evidence(3)
        assert tracker.remaining_evidence_capacity() == 1
        tracker.record_evidence(1)
        assert tracker.remaining_evidence_capacity() == 0
        assert any("Maximum evidence volume (4) reached." in note for note in tracker.notes)

    def test_wall_clock_duration_timeout_halts_and_records_note(self) -> None:
        limits = ExecutionLimits(max_duration_seconds=5.0, max_iterations=10)
        with patch("src.engine.guardrails.time.monotonic", side_effect=[100.0, 106.5]):
            tracker = ExecutionBudgetTracker(limits=limits)
            assert tracker.can_iterate() is False

        assert any("Wall-clock duration limit (5.0s) reached." in note for note in tracker.notes)

    def test_cooperative_cancellation_raises(self) -> None:
        cancel_event = asyncio.Event()
        limits = ExecutionLimits()
        tracker = ExecutionBudgetTracker(limits=limits, cancel_event=cancel_event)

        tracker.check_cancelled()
        cancel_event.set()
        with pytest.raises(InvestigationCancelledError, match="cancelled"):
            tracker.check_cancelled()
        with pytest.raises(InvestigationCancelledError):
            tracker.can_iterate()
