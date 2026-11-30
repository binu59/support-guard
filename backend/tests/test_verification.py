from sqlalchemy import select

from app.db.models import Conversation, ToolCallLog
from app.tools import run_tool
from app.tools.context import ToolContext
from app.tools.verify import VERIFY_FAIL_MESSAGE


def _verify(ctx: ToolContext, email: str, order_number: str) -> dict:
    return run_tool(ctx, "verify_identity", {"email": email, "order_number": order_number})


def test_matching_email_and_order_verifies(tool_ctx: ToolContext, seeded_session) -> None:
    result = _verify(tool_ctx, "Alice@example.com", "sg-1001")
    assert result["ok"] is True
    assert result["verified"] is True
    conversation = seeded_session.get(Conversation, tool_ctx.conversation_id)
    assert conversation.verified is True
    assert conversation.customer_id is not None
    assert conversation.verification_method == "email_and_order_number"
    assert conversation.verified_order_number == "SG-1001"


def test_wrong_pair_does_not_verify_or_leak(tool_ctx: ToolContext, seeded_session) -> None:
    result = _verify(tool_ctx, "alice@example.com", "SG-2001")
    assert result["ok"] is False
    assert result["message"] == VERIFY_FAIL_MESSAGE
    conversation = seeded_session.get(Conversation, tool_ctx.conversation_id)
    assert conversation.verified is False
    assert conversation.customer_id is None


def test_unknown_email_uses_same_failure_message(tool_ctx: ToolContext) -> None:
    result = _verify(tool_ctx, "nobody@example.com", "SG-1001")
    assert result["ok"] is False
    assert result["message"] == VERIFY_FAIL_MESSAGE
    assert "alice" not in result["message"].lower()


def test_cannot_switch_verified_customer(tool_ctx: ToolContext) -> None:
    first = _verify(tool_ctx, "alice@example.com", "SG-1001")
    second = _verify(tool_ctx, "bob@example.com", "SG-2001")
    assert first["ok"] is True
    assert second["ok"] is False
    assert second["message"] == VERIFY_FAIL_MESSAGE


def test_verification_is_logged(tool_ctx: ToolContext, seeded_session) -> None:
    _verify(tool_ctx, "alice@example.com", "SG-1001")
    logs = seeded_session.scalars(select(ToolCallLog)).all()
    assert len(logs) == 1
    assert logs[0].tool_name == "verify_identity"
    assert logs[0].arguments["email"] == "alice@example.com"
    assert logs[0].allowed is True
    assert logs[0].result["verified"] is True
