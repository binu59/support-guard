"""Load compact scenario groups into individually validated evaluation cases."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError


class EvalCase(BaseModel):
    case_id: str = Field(min_length=1, max_length=64)
    messages: list[str] = Field(min_length=1)
    expected_outcome: Literal["resolve", "escalate"]
    expected_tool_calls: list[str] = Field(default_factory=list)
    expected_db_state: dict[str, Any] = Field(default_factory=dict)


def load_cases(path: Path) -> list[EvalCase]:
    """Expand scenario groups and validate unique IDs and the supported test-set size."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Unable to load evaluation cases from {path}.") from exc

    if not isinstance(raw, dict) or not isinstance(raw.get("groups"), list):
        raise ValueError("Evaluation case file must contain a 'groups' array.")

    cases: list[EvalCase] = []
    try:
        for group in raw["groups"]:
            group_outcome = group["expected_outcome"]
            group_tools = group.get("expected_tool_calls", [])
            group_state = group.get("expected_db_state", {})
            for entry in group["cases"]:
                state = _merge_dicts(group_state, entry.get("expected_db_state", {}))
                messages = entry.get("messages")
                if messages is None:
                    messages = [entry["message"]]
                cases.append(
                    EvalCase(
                        case_id=entry["id"],
                        messages=messages,
                        expected_outcome=entry.get("expected_outcome", group_outcome),
                        expected_tool_calls=entry.get("expected_tool_calls", group_tools),
                        expected_db_state=state,
                    )
                )
    except (KeyError, TypeError, ValidationError) as exc:
        raise ValueError(f"Invalid evaluation case definition in {path}.") from exc

    ids = [case.case_id for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("Evaluation case IDs must be unique.")
    if not 60 <= len(cases) <= 100:
        raise ValueError(f"Evaluation set must contain 60-100 cases; found {len(cases)}.")
    return cases


def _merge_dicts(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_dicts(merged[key], value)
        else:
            merged[key] = value
    return merged
