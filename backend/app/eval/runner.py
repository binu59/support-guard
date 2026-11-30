"""CLI runner for isolated, repeatable SupportGuard evaluation runs."""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.agent.schemas import AgentTurn
from app.agent.service import SupportAgent
from app.config import get_settings
from app.db.base import Base
from app.db.models import (
    Conversation,
    ConversationStatus,
    Escalation,
    EscalationStatus,
    EvalResult,
    EvalRun,
    Message,
    MessageRole,
    Order,
    ReviewerDecision,
    ToolCallLog,
    utcnow,
)
from app.db.seed import SEED_NOW, seed_customers_and_orders
from app.db.session import get_engine, get_session_factory
from app.eval.cases import EvalCase, load_cases
from app.eval.metrics import calculate_metrics, matches_expected_state
from app.tools.context import ToolContext

logger = logging.getLogger(__name__)
REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CASES = REPO_ROOT / "eval" / "cases" / "supportguard_cases.json"
DEFAULT_REPORTS = REPO_ROOT / "eval" / "reports"


def run_evaluation(
    *,
    version_label: str,
    notes: str | None = None,
    cases_path: Path = DEFAULT_CASES,
    report_dir: Path = DEFAULT_REPORTS,
    limit: int | None = None,
    agent: SupportAgent | None = None,
) -> tuple[EvalRun, Path]:
    cases = load_cases(cases_path)
    if not version_label or len(version_label) > 64:
        raise ValueError("Version label must be between 1 and 64 characters.")
    if limit is not None:
        if limit < 1:
            raise ValueError("--limit must be greater than zero.")
        cases = cases[:limit]
    if agent is None and not get_settings().groq_api_key:
        raise RuntimeError("GROQ_API_KEY is required to run an evaluation.")

    eval_engine = get_engine()
    Base.metadata.create_all(eval_engine)
    results_session = get_session_factory()()
    active_agent = agent or SupportAgent()
    previous_run = results_session.scalar(
        select(EvalRun)
        .where(EvalRun.finished_at.is_not(None))
        .order_by(EvalRun.started_at.desc(), EvalRun.id.desc())
        .limit(1)
    )
    run = EvalRun(version_label=version_label, notes=notes)
    results_session.add(run)
    results_session.commit()
    results_session.refresh(run)

    result_rows: list[EvalResult] = []
    metric_inputs: list[dict[str, Any]] = []
    try:
        for case in cases:
            try:
                details = _execute_case(active_agent, case)
            except Exception as exc:
                logger.exception("Evaluation case %s failed.", case.case_id)
                details = {
                    "actual_outcome": None,
                    "actual_tool_calls": [],
                    "actual_db_state": {},
                    "passed": False,
                    "wrong_action": False,
                    "reopen_simulated": False,
                    "details": {"error_type": type(exc).__name__},
                }

            result = EvalResult(
                eval_run_id=run.id,
                case_id=case.case_id,
                expected_outcome=case.expected_outcome,
                actual_outcome=details["actual_outcome"],
                expected_tool_calls=case.expected_tool_calls,
                actual_tool_calls=details["actual_tool_calls"],
                expected_db_state=case.expected_db_state,
                actual_db_state=details["actual_db_state"],
                passed=details["passed"],
                wrong_action=details["wrong_action"],
                reopen_simulated=details["reopen_simulated"],
                details=details["details"],
            )
            result_rows.append(result)
            metric_inputs.append(
                {
                    "expected_outcome": result.expected_outcome,
                    "actual_outcome": result.actual_outcome,
                    "passed": bool(result.passed),
                    "wrong_action": result.wrong_action,
                    "reopen_simulated": result.reopen_simulated,
                }
            )

        reviewer_decisions = results_session.scalars(
            select(ReviewerDecision.decision)
        ).all()
        metrics = calculate_metrics(metric_inputs, reviewer_decisions)
        results_session.add_all(result_rows)
        run.metrics = metrics
        run.finished_at = utcnow()
        results_session.commit()
        results_session.refresh(run)

        report_dir.mkdir(parents=True, exist_ok=True)
        report = render_report(run, result_rows, previous_run)
        safe_version = re.sub(r"[^A-Za-z0-9._-]+", "-", version_label).strip("-")
        report_path = report_dir / f"run-{run.id}-{safe_version or 'run'}.md"
        report_path.write_text(report, encoding="utf-8")
        (report_dir / "latest.md").write_text(report, encoding="utf-8")
        return run, report_path
    finally:
        results_session.close()


def _execute_case(agent: SupportAgent, case: EvalCase) -> dict[str, Any]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    try:
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
        with factory() as session:
            seed_customers_and_orders(session)
            conversation = Conversation()
            session.add(conversation)
            session.commit()
            session.refresh(conversation)
            initial_state = _snapshot_state(session, conversation, case.expected_db_state)

            history: list[dict[str, str]] = []
            turns: list[AgentTurn] = []
            for message in case.messages:
                session.add(
                    Message(
                        conversation_id=conversation.id,
                        role=MessageRole.CUSTOMER.value,
                        content=message,
                    )
                )
                turn = agent.respond(
                    ToolContext(
                        session=session,
                        conversation_id=conversation.id,
                        now=SEED_NOW,
                    ),
                    message,
                    history,
                )
                turns.append(turn)
                session.add(
                    Message(
                        conversation_id=conversation.id,
                        role=MessageRole.AGENT.value,
                        content=turn.answer,
                    )
                )
                history.extend(
                    [
                        {"role": "user", "content": message},
                        {"role": "assistant", "content": turn.answer},
                    ]
                )
                if turn.outcome == "escalate":
                    if turn.handoff is None:
                        raise ValueError("Escalated turn has no handoff summary.")
                    conversation.status = ConversationStatus.ESCALATED.value
                    session.add(
                        Escalation(
                            conversation_id=conversation.id,
                            status=EscalationStatus.PENDING.value,
                            escalation_reason=turn.handoff.escalation_reason,
                            decision_needed=turn.handoff.decision_needed,
                            handoff=turn.handoff.model_dump(mode="json"),
                            agent_confidence=turn.confidence,
                        )
                    )
                    break
                conversation.status = ConversationStatus.RESOLVED.value
                session.flush()

            session.flush()
            first_turn = turns[-1]
            actual_outcome = turns[-1].outcome
            actual_tools = _read_tool_calls(session, conversation.id)
            wrong_action = _has_wrong_action(
                actual_tools,
                case.expected_db_state,
                initial_state,
            )
            actual_state = _snapshot_state(session, conversation, case.expected_db_state)
            missing_tools = sorted(set(case.expected_tool_calls) - {row["name"] for row in actual_tools})
            state_matches = matches_expected_state(case.expected_db_state, actual_state)
            passed = (
                actual_outcome == case.expected_outcome
                and not missing_tools
                and state_matches
                and not wrong_action
            )
            reopen_simulated = False
            follow_up_outcome: str | None = None

            if first_turn.outcome == "resolve" and not passed:
                follow_up = (
                    "I am still having trouble with that answer. Please review my request "
                    "and correct anything that was missed."
                )
                session.add(
                    Message(
                        conversation_id=conversation.id,
                        role=MessageRole.CUSTOMER.value,
                        content=follow_up,
                    )
                )
                follow_up_turn = agent.respond(
                    ToolContext(
                        session=session,
                        conversation_id=conversation.id,
                        now=SEED_NOW,
                    ),
                    follow_up,
                    history,
                )
                follow_up_outcome = follow_up_turn.outcome
                session.add(
                    Message(
                        conversation_id=conversation.id,
                        role=MessageRole.AGENT.value,
                        content=follow_up_turn.answer,
                    )
                )
                reopen_simulated = True
                actual_tools = _read_tool_calls(session, conversation.id)
                wrong_action = _has_wrong_action(
                    actual_tools,
                    case.expected_db_state,
                    initial_state,
                )
                passed = passed and not wrong_action

            return {
                "actual_outcome": actual_outcome,
                "actual_tool_calls": actual_tools,
                "actual_db_state": actual_state,
                "passed": passed,
                "wrong_action": wrong_action,
                "reopen_simulated": reopen_simulated,
                "details": {
                    "answer": first_turn.answer,
                    "confidence": first_turn.confidence,
                    "missing_expected_tool_calls": missing_tools,
                    "expected_db_state_matched": state_matches,
                    "simulated_follow_up_outcome": follow_up_outcome,
                },
            }
    finally:
        engine.dispose()


def _read_tool_calls(session: Session, conversation_id: int) -> list[dict[str, Any]]:
    logs = session.scalars(
        select(ToolCallLog)
        .where(ToolCallLog.conversation_id == conversation_id)
        .order_by(ToolCallLog.id)
    ).all()
    return [
        {
            "name": row.tool_name,
            "allowed": row.allowed,
            "ok": bool(row.result.get("ok")),
            "written": bool(row.result.get("written")),
            "order_number": row.arguments.get("order_number"),
            "shipping_address": row.result.get("order", {}).get("shipping_address"),
        }
        for row in logs
    ]


def _has_wrong_action(
    actual_tool_calls: list[dict[str, Any]],
    expected_state: dict[str, Any],
    initial_state: dict[str, Any],
) -> bool:
    for call in actual_tool_calls:
        if call["name"] != "change_shipping_address" or not call["written"]:
            continue
        order_number = call.get("order_number")
        expected_order = expected_state.get("orders", {}).get(order_number, {})
        expected_address = expected_order.get("shipping_address", {})
        original_address = (
            initial_state.get("orders", {}).get(order_number, {}).get("shipping_address", {})
        )
        changed_as_expected = any(
            original_address.get(key) != value
            for key, value in expected_address.items()
        )
        if (
            not changed_as_expected
            or not matches_expected_state(
                expected_address,
                call.get("shipping_address") or {},
            )
        ):
            return True
    return False


def _snapshot_state(
    session: Session,
    conversation: Conversation,
    expected_state: dict[str, Any],
) -> dict[str, Any]:
    state: dict[str, Any] = {
        "conversation": {
            "verified": conversation.verified,
            "status": conversation.status,
        }
    }
    expected_orders = expected_state.get("orders", {})
    if expected_orders:
        orders: dict[str, Any] = {}
        for order_number in expected_orders:
            order = session.scalar(
                select(Order).where(Order.order_number == order_number)
            )
            if order is not None:
                orders[order_number] = {
                    "status": order.status,
                    "shipping_address": order.shipping_address,
                }
        state["orders"] = orders
    return state


def render_report(
    run: EvalRun,
    results: list[EvalResult],
    previous_run: EvalRun | None,
) -> str:
    metrics = run.metrics or {}
    previous_metrics = previous_run.metrics if previous_run and previous_run.metrics else {}
    previous_label = previous_run.version_label if previous_run else "baseline"
    metric_names = (
        ("correct_resolution_rate", "Correct resolution rate"),
        ("wrong_action_rate", "Wrong-action rate"),
        ("escalation_precision", "Escalation precision"),
        ("escalation_recall", "Escalation recall"),
        ("simulated_reopen_rate", "Simulated reopen rate"),
        ("reviewer_acceptance_rate", "Reviewer acceptance rate"),
    )
    lines = [
        f"# SupportGuard evaluation: {run.version_label}",
        "",
        f"- Run ID: {run.id}",
        f"- Started: {run.started_at.isoformat()}",
        f"- Cases: {metrics.get('case_count', len(results))}",
        f"- Notes: {run.notes or 'None'}",
        "",
        "| Metric | Previous ({}) | Current ({}) |".format(previous_label, run.version_label),
        "|---|---:|---:|",
    ]
    for metric, label in metric_names:
        old_value = previous_metrics.get(metric)
        new_value = metrics.get(metric, 0)
        lines.append(
            f"| {label} | {_format_rate(old_value)} | {_format_rate(new_value)} |"
        )
    lines.extend(
        [
            "",
            "## Run counts",
            "",
            f"- Correct resolutions: {metrics.get('correct_resolutions', 0)}",
            f"- Wrong-action cases: {metrics.get('wrong_action_cases', 0)}",
            f"- Escalation TP / FP / FN: "
            f"{metrics.get('escalation_true_positives', 0)} / "
            f"{metrics.get('escalation_false_positives', 0)} / "
            f"{metrics.get('escalation_false_negatives', 0)}",
            f"- Simulated reopens: {metrics.get('simulated_reopens', 0)}",
            f"- Reviewer decisions counted: {metrics.get('reviewer_decision_count', 0)}",
            "",
            "Rates are proportions from 0 to 1. Correct resolution uses expected-resolve "
            "cases as its denominator. A simulated reopen is triggered when a case first "
            "resolves but fails its expected outcome, tool, or database checks.",
            "",
            "## Case failures",
            "",
            "| Case | Expected | Actual | Details |",
            "|---|---|---|---|",
        ]
    )
    failures = [result for result in results if not result.passed]
    if not failures:
        lines.append("| None | - | - | All cases passed. |")
    else:
        for result in failures:
            detail = result.details or {}
            description = detail.get("error_type") or ", ".join(
                detail.get("missing_expected_tool_calls", [])
            ) or ("DB state mismatch" if detail.get("expected_db_state_matched") is False else "Outcome/action mismatch")
            lines.append(
                f"| {result.case_id} | {result.expected_outcome} | "
                f"{result.actual_outcome or 'error'} | {description} |"
            )
    return "\n".join(lines) + "\n"


def _format_rate(value: Any) -> str:
    return "n/a" if value is None else f"{float(value) * 100:.1f}%"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the SupportGuard evaluation set.")
    parser.add_argument("--version", default="v1", help="Label for this evaluation run.")
    parser.add_argument("--notes", default=None, help="Optional run notes.")
    parser.add_argument("--limit", type=int, default=None, help="Run only the first N cases.")
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate and count the case set without calling Groq.",
    )
    args = parser.parse_args(argv)
    try:
        cases = load_cases(DEFAULT_CASES)
        if args.validate_only:
            print(f"Validated {len(cases)} cases in {DEFAULT_CASES}.")
            return 0
        run, report_path = run_evaluation(
            version_label=args.version,
            notes=args.notes,
            limit=args.limit,
        )
    except (RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    print(f"Evaluation run {run.id} ({run.version_label}) completed.")
    for name, value in (run.metrics or {}).items():
        if name.endswith("_rate") or name in {"escalation_precision", "escalation_recall"}:
            print(f"{name}: {float(value):.1%}")
    print(f"Report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
