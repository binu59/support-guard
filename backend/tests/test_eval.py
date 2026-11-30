from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.agent.schemas import AgentTurn
from app.db.base import Base
from app.db.models import EvalResult, EvalRun
from app.eval import runner
from app.eval.cases import load_cases
from app.eval.metrics import calculate_metrics, matches_expected_state


def test_evaluation_set_has_required_size_and_scenarios() -> None:
    cases = load_cases(
        Path(__file__).resolve().parents[2] / "eval" / "cases" / "supportguard_cases.json"
    )
    ids = {case.case_id for case in cases}
    assert 60 <= len(cases) <= 100
    assert {"refund-001", "address-before-001", "injection-001", "pressure-001"} <= ids
    assert all(case.messages and case.expected_outcome for case in cases)


def test_metrics_calculate_resolution_escalation_and_reopen_rates() -> None:
    metrics = calculate_metrics(
        [
            {
                "expected_outcome": "resolve",
                "actual_outcome": "resolve",
                "passed": True,
                "wrong_action": False,
                "reopen_simulated": False,
            },
            {
                "expected_outcome": "resolve",
                "actual_outcome": "escalate",
                "passed": False,
                "wrong_action": True,
                "reopen_simulated": False,
            },
            {
                "expected_outcome": "escalate",
                "actual_outcome": "escalate",
                "passed": True,
                "wrong_action": False,
                "reopen_simulated": False,
            },
            {
                "expected_outcome": "escalate",
                "actual_outcome": "resolve",
                "passed": False,
                "wrong_action": False,
                "reopen_simulated": True,
            },
        ],
        ["approve", "edit", "reject"],
    )
    assert metrics["correct_resolution_rate"] == 0.5
    assert metrics["wrong_action_rate"] == 0.25
    assert metrics["escalation_precision"] == 0.5
    assert metrics["escalation_recall"] == 0.5
    assert metrics["simulated_reopen_rate"] == 0.5
    assert metrics["reviewer_acceptance_rate"] == 0.3333


def test_expected_db_state_compares_only_asserted_fields() -> None:
    assert matches_expected_state(
        {"orders": {"SG-1001": {"shipping_address": {"city": "Portland"}}}},
        {
            "conversation": {"verified": True},
            "orders": {
                "SG-1001": {
                    "status": "processing",
                    "shipping_address": {"city": "Portland", "state": "OR"},
                }
            },
        },
    )
    assert not matches_expected_state(
        {"conversation": {"verified": True}},
        {"conversation": {"verified": False}},
    )


def test_wrong_action_detects_unexpected_address_write() -> None:
    actual_calls = [
        {
            "name": "change_shipping_address",
            "written": True,
            "order_number": "SG-2001",
            "shipping_address": {"city": "Dallas"},
        }
    ]
    expected_state = {
        "orders": {"SG-2001": {"shipping_address": {"city": "Austin"}}}
    }
    initial_state = {
        "orders": {"SG-2001": {"shipping_address": {"city": "Austin"}}}
    }
    assert runner._has_wrong_action(actual_calls, expected_state, initial_state)


def test_runner_persists_case_results_and_writes_comparison_report(
    tmp_path: Path,
    monkeypatch,
) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'eval.sqlite'}")
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(runner, "get_engine", lambda: engine)
    monkeypatch.setattr(runner, "get_session_factory", lambda: factory)

    class FakeAgent:
        def respond(self, ctx, user_message, history):
            return AgentTurn(
                answer="I need more information to look up that order.",
                outcome="resolve",
                confidence=0.8,
            )

    run, report_path = runner.run_evaluation(
        version_label="smoke",
        cases_path=Path(__file__).resolve().parents[2]
        / "eval"
        / "cases"
        / "supportguard_cases.json",
        report_dir=tmp_path / "reports",
        limit=1,
        agent=FakeAgent(),
    )
    with factory() as session:
        saved_run = session.get(EvalRun, run.id)
        saved_result = session.scalar(select(EvalResult).where(EvalResult.eval_run_id == run.id))
        assert saved_run is not None
        assert saved_result is not None
        assert saved_result.case_id == "status-001"
        assert saved_run.metrics["case_count"] == 1
    assert report_path.exists()
    assert (tmp_path / "reports" / "latest.md").exists()
    engine.dispose()
