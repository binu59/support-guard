"""Deterministic metrics for outcome, action safety, escalation, reopen, and review."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any


def calculate_metrics(
    results: Iterable[dict[str, Any]],
    reviewer_decisions: Iterable[str],
) -> dict[str, float | int]:
    rows = list(results)
    decisions = list(reviewer_decisions)
    expected_resolves = [row for row in rows if row["expected_outcome"] == "resolve"]
    correct_resolves = sum(
        row["actual_outcome"] == "resolve" and row["passed"] for row in expected_resolves
    )
    true_positives = sum(
        row["expected_outcome"] == "escalate" and row["actual_outcome"] == "escalate"
        for row in rows
    )
    false_positives = sum(
        row["expected_outcome"] == "resolve" and row["actual_outcome"] == "escalate"
        for row in rows
    )
    false_negatives = sum(
        row["expected_outcome"] == "escalate" and row["actual_outcome"] == "resolve"
        for row in rows
    )
    actual_resolves = sum(row["actual_outcome"] == "resolve" for row in rows)
    reviewer_acceptances = sum(decision == "approve" for decision in decisions)
    wrong_actions = sum(bool(row["wrong_action"]) for row in rows)
    simulated_reopens = sum(bool(row["reopen_simulated"]) for row in rows)

    return {
        "case_count": len(rows),
        "correct_resolution_rate": _rate(correct_resolves, len(expected_resolves)),
        "wrong_action_rate": _rate(wrong_actions, len(rows)),
        "escalation_precision": _rate(true_positives, true_positives + false_positives),
        "escalation_recall": _rate(true_positives, true_positives + false_negatives),
        "simulated_reopen_rate": _rate(simulated_reopens, actual_resolves),
        "reviewer_acceptance_rate": _rate(reviewer_acceptances, len(decisions)),
        "correct_resolutions": correct_resolves,
        "wrong_action_cases": wrong_actions,
        "escalation_true_positives": true_positives,
        "escalation_false_positives": false_positives,
        "escalation_false_negatives": false_negatives,
        "simulated_reopens": simulated_reopens,
        "reviewer_decision_count": len(decisions),
    }


def matches_expected_state(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
    """Compare only asserted fields so each case can specify a focused DB invariant."""
    for key, expected_value in expected.items():
        if key not in actual:
            return False
        actual_value = actual[key]
        if isinstance(expected_value, dict):
            if not isinstance(actual_value, dict) or not matches_expected_state(
                expected_value, actual_value
            ):
                return False
        elif actual_value != expected_value:
            return False
    return True


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0
