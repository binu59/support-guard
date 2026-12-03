import json
import logging
from collections.abc import Generator
from copy import deepcopy
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.service import SupportAgent
from app.api.routes import get_agent
from app.db.models import Conversation, Message, ToolCallLog
from app.db.session import get_session
from app.main import app


def _draft(answer: str) -> str:
    return json.dumps(
        {
            "answer": answer,
            "confidence": 0.9,
            "escalate": False,
            "customer_issue": "Customer asked about a return.",
            "recommended_next_step": "Answer using the approved return policy.",
            "open_questions": [],
        }
    )


class _ToolCallMessage:
    def __init__(self, tool_name: str, arguments: str) -> None:
        self.content = None
        self.tool_calls = [
            SimpleNamespace(
                id="call-1",
                function=SimpleNamespace(name=tool_name, arguments=arguments),
            )
        ]

class _FlowGateway:
    def __init__(self) -> None:
        self.sent_messages: list[list[dict]] = []
        self.fail = False

    def complete(self, **kwargs):
        messages = kwargs["messages"]
        self.sent_messages.append(deepcopy(messages))
        if self.fail:
            raise RuntimeError("mock Groq failure")
        if kwargs.get("response_format"):
            verified_context = any(
                "Verified order:" in str(message.get("content", ""))
                for message in messages
            )
            answer = (
                "This order is eligible for a return assessment."
                if verified_context
                else "Standard items may be returned within the stated return window."
            )
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=_draft(answer)))]
            )

        has_tool_call = any(message.get("role") == "assistant" and "tool_calls" in message
                            for message in messages)
        latest_content = str(messages[-1].get("content", ""))
        if has_tool_call:
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="Continue safely.", tool_calls=None)
                    )
                ]
            )
        if "return policy" in latest_content.lower() or "shipping policy" in latest_content.lower():
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=_ToolCallMessage(
                            "search_policies",
                            json.dumps(
                                {
                                    "query": "return policy"
                                    if "return policy" in latest_content.lower()
                                    else "shipping policy",
                                    "top_k": 4,
                                }
                            ),
                        )
                    )
                ]
            )
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=_ToolCallMessage(
                        "verify_identity",
                        '{"email":"eve@example.com","order_number":"SG-5001"}',
                    )
                    if "SG-5001" in latest_content
                    else _ToolCallMessage("check_return_eligibility", "{}")
                    if "Can I return" in latest_content
                    else SimpleNamespace(content="I can help with that.", tool_calls=None)
                )
            ]
        )


@pytest.fixture()
def client_with_agent(
    seeded_session: Session,
) -> Generator[tuple[TestClient, _FlowGateway], None, None]:
    gateway = _FlowGateway()

    def override_session():
        yield seeded_session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_agent] = lambda: SupportAgent(gateway)
    with TestClient(app) as client:
        yield client, gateway
    app.dependency_overrides.clear()


def test_chat_exception_logs_traceback_with_conversation_and_request_ids(
    client_with_agent: tuple[TestClient, _FlowGateway],
    caplog: pytest.LogCaptureFixture,
) -> None:
    client, gateway = client_with_agent
    gateway.fail = True
    conversation_id = client.post("/conversations").json()["conversation_id"]

    with caplog.at_level(logging.ERROR, logger="app.api.routes"):
        response = client.post(
            "/chat",
            json={
                "conversation_id": conversation_id,
                "message": "What is the return policy?",
            },
        )

    assert response.status_code == 502
    assert response.json()["detail"] == (
        "The support agent could not complete this request. Please try again."
    )
    error_logs = [
        record
        for record in caplog.records
        if "Chat request failed" in record.getMessage()
    ]
    assert error_logs
    assert f"conversation {conversation_id}" in error_logs[-1].getMessage()
    assert "request_id=" in error_logs[-1].getMessage()
    assert error_logs[-1].exc_info is not None
    assert "mock Groq failure" in caplog.text


def test_unverified_multi_turn_chat_cannot_verify_with_identity_in_chat(
    client_with_agent: tuple[TestClient, _FlowGateway],
    seeded_session: Session,
) -> None:
    client, gateway = client_with_agent
    conversation_id = client.post("/conversations").json()["conversation_id"]
    first = client.post(
        "/chat",
        json={
            "conversation_id": conversation_id,
            "message": "I want to check the return eligibility of my parcel.",
        },
    )
    second = client.post(
        "/chat",
        json={"conversation_id": conversation_id, "message": "eve@example.com"},
    )
    third = client.post(
        "/chat",
        json={"conversation_id": conversation_id, "message": "SG-5001"},
    )

    assert first.status_code == second.status_code == third.status_code == 200
    conversation = seeded_session.get(Conversation, conversation_id)
    assert conversation is not None
    assert conversation.verified is False
    assert "Verify your order" in third.json()["answer"]
    assert first.json()["needs_verification"] is True
    assert second.json()["needs_verification"] is True
    assert third.json()["needs_verification"] is True
    assert gateway.sent_messages == []
    assert not seeded_session.scalars(
        select(ToolCallLog).where(
            ToolCallLog.conversation_id == conversation_id,
            ToolCallLog.tool_name == "verify_identity",
        )
    ).all()


def test_verified_return_uses_order_from_verification_form(
    client_with_agent: tuple[TestClient, _FlowGateway],
    seeded_session: Session,
) -> None:
    client, gateway = client_with_agent
    conversation_id = client.post("/conversations").json()["conversation_id"]
    verified = client.post(
        "/verify",
        json={
            "conversation_id": conversation_id,
            "email": "eve@example.com",
            "order_number": "SG-5001",
        },
    )
    assert verified.status_code == 200

    response = client.post(
        "/chat",
        json={
            "conversation_id": conversation_id,
            "message": "Can I return this?",
        },
    )

    assert response.status_code == 200
    call = seeded_session.scalar(
        select(ToolCallLog).where(
            ToolCallLog.conversation_id == conversation_id,
            ToolCallLog.tool_name == "check_return_eligibility",
        )
    )
    assert call is not None
    assert call.arguments["order_number"] == "SG-5001"
    assert "This order is eligible" in response.json()["answer"]
    assert any(
        "Do not ask for email or order number again." in str(message.get("content", ""))
        for batch in gateway.sent_messages
        for message in batch
    )


def test_verified_customer_can_select_another_order_from_database_options(
    client_with_agent: tuple[TestClient, _FlowGateway],
    seeded_session: Session,
) -> None:
    client, _ = client_with_agent
    conversation_id = client.post("/conversations").json()["conversation_id"]
    client.post(
        "/verify",
        json={
            "conversation_id": conversation_id,
            "email": "eve@example.com",
            "order_number": "SG-5001",
        },
    )

    options = client.post(
        "/chat",
        json={
            "conversation_id": conversation_id,
            "message": "Show me my other orders.",
        },
    )
    assert options.status_code == 200
    assert "SG-5001" in options.json()["answer"]
    assert "SG-5002" in options.json()["answer"]
    assert "Which order" in options.json()["answer"]

    selected = client.post(
        "/chat",
        json={"conversation_id": conversation_id, "message": "SG-5002"},
    )
    assert selected.status_code == 200
    conversation = seeded_session.get(Conversation, conversation_id)
    assert conversation is not None
    assert conversation.verified_order_number == "SG-5002"

    client.post(
        "/chat",
        json={"conversation_id": conversation_id, "message": "Can I return this?"},
    )
    call = seeded_session.scalar(
        select(ToolCallLog).where(
            ToolCallLog.conversation_id == conversation_id,
            ToolCallLog.tool_name == "check_return_eligibility",
        )
    )
    assert call is not None
    assert call.arguments["order_number"] == "SG-5002"


def test_unverified_email_order_and_combined_input_get_same_guidance(
    client_with_agent: tuple[TestClient, _FlowGateway],
    seeded_session: Session,
) -> None:
    client, _ = client_with_agent
    conversation_id = client.post("/conversations").json()["conversation_id"]
    responses = [
        client.post(
            "/chat",
            json={"conversation_id": conversation_id, "message": " eve@example.com "},
        ),
        client.post(
            "/chat",
            json={"conversation_id": conversation_id, "message": "SG-5001"},
        ),
        client.post(
            "/chat",
            json={
                "conversation_id": conversation_id,
                "message": "EVE@example.com SG 5001",
            },
        ),
    ]

    assert all(response.status_code == 200 for response in responses)
    answers = [response.json()["answer"] for response in responses]
    assert len(set(answers)) == 1
    assert all(response.json()["needs_verification"] for response in responses)
    assert all("Eve" not in answer and "SG-5001" not in answer for answer in answers)
    messages = seeded_session.query(Message).filter_by(conversation_id=conversation_id).all()
    assert len(messages) == 6


def test_groq_history_has_canonical_tool_pairs_and_gate_turns(
    client_with_agent: tuple[TestClient, _FlowGateway],
    seeded_session: Session,
    caplog: pytest.LogCaptureFixture,
) -> None:
    client, gateway = client_with_agent
    conversation_id = client.post("/conversations").json()["conversation_id"]
    with caplog.at_level(logging.INFO, logger="app.agent.service"):
        for message in (
            "What is the return policy?",
            "eve@example.com",
            "SG-5001",
            "What is the shipping policy?",
        ):
            response = client.post(
                "/chat",
                json={"conversation_id": conversation_id, "message": message},
            )
            assert response.status_code == 200
            if "policy" in message:
                assert response.json()["needs_verification"] is False
            else:
                assert response.json()["needs_verification"] is True

    assert len(gateway.sent_messages) >= 2
    allowed_keys = {
        "system": {"role", "content"},
        "user": {"role", "content"},
        "assistant": {"role", "content", "tool_calls"},
        "tool": {"role", "tool_call_id", "content"},
    }
    assert all(
        message["role"] in allowed_keys and set(message) <= allowed_keys[message["role"]]
        for batch in gateway.sent_messages
        for message in batch
    )
    assert all(
        isinstance(message.get("content"), str)
        for batch in gateway.sent_messages
        for message in batch
    )
    assert all(
        "eve@example.com" not in json.dumps(batch)
        and "SG-5001" not in json.dumps(batch)
        for batch in gateway.sent_messages
    )
    groq_logs = [
        record.getMessage()
        for record in caplog.records
        if "Groq request messages" in record.getMessage()
    ]
    assert groq_logs
    assert all(
        f"conversation_id={conversation_id}" in message and "request_id=" in message
        for message in groq_logs
    )
    assert all(
        "eve@example.com" not in message and "SG-5001" not in message
        for message in groq_logs
    )
    assert any(
        message.get("role") == "assistant" and message.get("tool_calls")
        for batch in gateway.sent_messages
        for message in batch
    )
    for batch in gateway.sent_messages:
        for index, message in enumerate(batch):
            if message.get("role") != "assistant" or "tool_calls" not in message:
                continue
            expected_ids = [call["id"] for call in message["tool_calls"]]
            actual_ids = [
                result.get("tool_call_id")
                for result in batch[index + 1 : index + 1 + len(expected_ids)]
            ]
            assert actual_ids == expected_ids
    persisted = seeded_session.query(Message).filter_by(conversation_id=conversation_id).all()
    assert len(persisted) == 8


def test_groq_message_logging_redacts_verified_order_identifier(
    client_with_agent: tuple[TestClient, _FlowGateway],
    caplog: pytest.LogCaptureFixture,
) -> None:
    client, _ = client_with_agent
    conversation_id = client.post("/conversations").json()["conversation_id"]
    client.post(
        "/verify",
        json={
            "conversation_id": conversation_id,
            "email": "eve@example.com",
            "order_number": "SG-5001",
        },
    )

    with caplog.at_level(logging.INFO, logger="app.agent.service"):
        response = client.post(
            "/chat",
            json={
                "conversation_id": conversation_id,
                "message": "What is the return policy?",
            },
        )

    assert response.status_code == 200
    groq_logs = [
        record.getMessage()
        for record in caplog.records
        if "Groq request messages" in record.getMessage()
    ]
    assert groq_logs
    assert all("SG-5001" not in message and "eve@example.com" not in message for message in groq_logs)
    assert any("[redacted order number]" in message for message in groq_logs)
