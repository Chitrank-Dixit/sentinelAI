"""Synthetic incident evaluation harness (SPEC-002 AC-012)."""

from src.eval.runner import evaluate_scenario
from src.eval.scenarios import get_builtin_scenarios

__all__ = ["evaluate_scenario", "get_builtin_scenarios"]
