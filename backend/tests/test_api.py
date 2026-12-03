from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.schemas import (
    AgentTurn,
    HandoffCustomer,
    HandoffSummary,
)
from app.api.routes import get_agent
from app.db.models import (
    Conversation,
    ReviewerDecision,
    ToolCallLog,
)
from app.db.session import get_session
from app.main import app


class EscalatingFakeAgent:
    def respond(self, ctx, user_message, history):
        return AgentTurn(
            answer="A human reviewer will assess your request.",
            outcome="escalate",
            confidence=0.9,
            handoff=HandoffSummary(
                escalation_reason="refund_requested",
                decision_needed="Review the refund request.",
                customer=HandoffCustomer(
                    id=None,
                    verified=False,
                    verification_method=None,
                ),
                customer_issue="Customer requested a refund.",
                actions_taken=[],
                actions_not_taken=["No refund was issued."],
                sources=[],
                agent_confidence=0.9,
                recommended_next_step="Review the request.",
                open_questions=[],
            ),
        )


@pytest.fixture()
def api_client(seeded_session: Session) -> Generator[TestClient, None, None]:
    def override_session():
        yield seeded_session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_agent] = EscalatingFakeAgent
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def test_health_checks_database(api_client: TestClient) -> None:
    response = api_client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_create_and_verify_conversation(
    api_client: TestClient,
    seeded_session: Session,
) -> None:
    created = api_client.post("/conversations")
    assert created.status_code == 201
    conversation_id = created.json()["conversation_id"]

    response = api_client.post(
        "/verify",
        json={
            "conversation_id": conversation_id,
            "email": "  ALICE@EXAMPLE.COM ",
            "order_number": " sg 1001 ",
        },
    )
    assert response.status_code == 200
    assert response.json()["verified"] is True
    conversation = seeded_session.get(Conversation, conversation_id)
    assert conversation.verified is True
    assert seeded_session.scalar(select(ToolCallLog)).tool_name == "verify_identity"


def test_chat_escalation_transcript_and_reviewer_decision(
    api_client: TestClient,
    seeded_session: Session,
) -> None:
    response = api_client.post(
        "/conversations",
    )
    conversation_id = response.json()["conversation_id"]

    chat_response = api_client.post(
        "/chat",
        json={"conversation_id": conversation_id, "message": "Please refund my order."},
    )
    assert chat_response.status_code == 200
    chat_data = chat_response.json()
    assert chat_data["outcome"] == "escalate"
    escalation_id = chat_data["escalation_id"]
    assert escalation_id is not None

    detail = api_client.get(f"/escalations/{escalation_id}")
    assert detail.status_code == 200
    assert len(detail.json()["transcript"]) == 2
    assert detail.json()["handoff"]["actions_not_taken"] == ["No refund was issued."]
    assert len(api_client.get("/escalations").json()) == 1

    decision_response = api_client.post(
        f"/escalations/{escalation_id}/decision",
        json={
            "decision": "edit",
            "reason": "Clarified next steps.",
            "edited_text": "A reviewer will follow up shortly.",
        },
    )
    assert decision_response.status_code == 200
    assert decision_response.json()["status"] == "decided"
    saved = seeded_session.scalar(select(ReviewerDecision))
    assert saved is not None
    assert saved.edited_text == "A reviewer will follow up shortly."
    assert api_client.get("/escalations").json() == []

    duplicate = api_client.post(
        f"/escalations/{escalation_id}/decision",
        json={"decision": "approve"},
    )
    assert duplicate.status_code == 409


def test_edit_decision_requires_edited_text(api_client: TestClient) -> None:
    response = api_client.post(
        "/escalations/1/decision",
        json={"decision": "edit"},
    )
    assert response.status_code == 422
