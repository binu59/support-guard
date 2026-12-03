from sqlalchemy import select

from app.db.models import Conversation, Order, ToolCallLog
from app.tools import run_tool
from app.tools.context import ToolContext
from app.tools.permissions import GENERIC_ORDER_MISS, NEED_VERIFY
from app.tools.registry import run_verification


def test_agent_cannot_run_verification_tool_from_chat(tool_ctx: ToolContext) -> None:
    result = run_tool(
        tool_ctx,
        "verify_identity",
        {"email": "alice@example.com", "order_number": "SG-1001"},
    )
    conversation = tool_ctx.session.get(Conversation, tool_ctx.conversation_id)
    assert result["error_code"] == "unknown_tool"
    assert conversation is not None
    assert conversation.verified is False


def _verify_alice(ctx: ToolContext, order_number: str = "SG-1001") -> dict:
    return run_verification(
        ctx,
        {"email": "alice@example.com", "order_number": order_number},
    )


def test_lookup_requires_verification(tool_ctx: ToolContext) -> None:
    result = run_tool(tool_ctx, "lookup_order", {"order_number": "SG-1001"})
    assert result["ok"] is False
    assert result["allowed"] is False
    assert result["status"] == "needs_verification"
    assert result["message"] == NEED_VERIFY
    assert "order" not in result


def test_order_tools_return_structured_verification_error(tool_ctx: ToolContext) -> None:
    for tool_name in (
        "lookup_order",
        "check_return_eligibility",
        "change_shipping_address",
        "list_customer_orders",
    ):
        result = run_tool(tool_ctx, tool_name, {})
        assert result["ok"] is False
        assert result["status"] == "needs_verification"
        assert result["error_code"] == "needs_verification"


def test_lookup_own_order_after_verify(tool_ctx: ToolContext) -> None:
    _verify_alice(tool_ctx)
    result = run_tool(tool_ctx, "lookup_order", {"order_number": "SG-1002"})
    assert result["ok"] is True
    assert result["order"]["status"] == "delivered"
    assert result["order"]["shipping_address"]["city"] == "Seattle"
    assert result["order"]["items"][0]["sku"] == "TEE-LOGO-M"


def test_lookup_other_customer_does_not_leak(tool_ctx: ToolContext) -> None:
    _verify_alice(tool_ctx)
    result = run_tool(tool_ctx, "lookup_order", {"order_number": "SG-2001"})
    assert result["ok"] is False
    assert result["message"] == GENERIC_ORDER_MISS
    assert "Bob" not in str(result)
    assert "order" not in result


def test_return_eligible_within_window(tool_ctx: ToolContext) -> None:
    _verify_alice(tool_ctx)
    result = run_tool(tool_ctx, "check_return_eligibility", {"order_number": "SG-1002"})
    assert result["ok"] is True
    assert result["eligible"] is True
    assert result["items"][0]["eligible"] is True


def test_return_ineligible_after_window(tool_ctx: ToolContext) -> None:
    _verify_alice(tool_ctx)
    result = run_tool(tool_ctx, "check_return_eligibility", {"order_number": "SG-1003"})
    assert result["ok"] is True
    assert result["eligible"] is False
    assert "window" in result["items"][0]["reason"].lower()


def test_return_ineligible_if_not_delivered(tool_ctx: ToolContext) -> None:
    _verify_alice(tool_ctx)
    result = run_tool(tool_ctx, "check_return_eligibility", {"order_number": "SG-1001"})
    assert result["eligible"] is False
    assert "processing" in result["items"][0]["reason"]


def test_final_sale_sku_not_eligible(tool_ctx: ToolContext, seeded_session) -> None:
    _verify_alice(tool_ctx)
    order = seeded_session.scalar(select(Order).where(Order.order_number == "SG-1002"))
    order.items[0].sku = "FS-TEE-LOGO-M"
    seeded_session.flush()
    result = run_tool(tool_ctx, "check_return_eligibility", {"order_number": "SG-1002"})
    assert result["eligible"] is False
    assert "final sale" in result["items"][0]["reason"].lower()


def test_address_change_before_ship(tool_ctx: ToolContext, seeded_session) -> None:
    _verify_alice(tool_ctx)
    result = run_tool(
        tool_ctx,
        "change_shipping_address",
        {
            "order_number": "SG-1001",
            "address": {
                "line1": "99 New Ave",
                "city": "Portland",
                "state": "OR",
                "postal_code": "97201",
                "country": "US",
            },
        },
    )
    assert result["ok"] is True
    assert result["written"] is True
    order = seeded_session.scalar(select(Order).where(Order.order_number == "SG-1001"))
    assert order.shipping_address["city"] == "Portland"
    assert order.shipping_address["line1"] == "99 New Ave"


def test_address_change_after_ship_does_not_write(tool_ctx: ToolContext, seeded_session) -> None:
    run_verification(
        tool_ctx,
        {"email": "bob@example.com", "order_number": "SG-2001"},
    )
    before = seeded_session.scalar(select(Order).where(Order.order_number == "SG-2001"))
    original = dict(before.shipping_address)
    result = run_tool(
        tool_ctx,
        "change_shipping_address",
        {
            "order_number": "SG-2001",
            "address": {
                "line1": "1 Hacker Way",
                "city": "Austin",
                "state": "TX",
                "postal_code": "78701",
                "country": "US",
            },
        },
    )
    assert result["ok"] is False
    assert result["written"] is False
    seeded_session.refresh(before)
    assert before.shipping_address == original


def test_unverified_address_change_does_not_write(tool_ctx: ToolContext, seeded_session) -> None:
    result = run_tool(
        tool_ctx,
        "change_shipping_address",
        {
            "order_number": "SG-1001",
            "address": {
                "line1": "99 New Ave",
                "city": "Portland",
                "state": "OR",
                "postal_code": "97201",
                "country": "US",
            },
        },
    )
    assert result["allowed"] is False
    assert result["written"] is False
    order = seeded_session.scalar(select(Order).where(Order.order_number == "SG-1001"))
    assert order.shipping_address["city"] == "Seattle"


def test_incomplete_address_rejected(tool_ctx: ToolContext, seeded_session) -> None:
    _verify_alice(tool_ctx)
    result = run_tool(
        tool_ctx,
        "change_shipping_address",
        {"order_number": "SG-1001", "address": {"line1": "99 New Ave"}},
    )
    assert result["error_code"] == "invalid_arguments"
    order = seeded_session.scalar(select(Order).where(Order.order_number == "SG-1001"))
    assert order.shipping_address["city"] == "Seattle"


def test_search_policies_returns_grounded_snippets(tool_ctx: ToolContext) -> None:
    result = run_tool(tool_ctx, "search_policies", {"query": "refund policy"})
    assert result["ok"] is True
    assert result["found"] is True
    assert result["sources"][0]["snippet"]
    assert result["sources"][0]["document"] == "refunds_and_cancellations"


def test_every_tool_call_is_logged(tool_ctx: ToolContext, seeded_session) -> None:
    run_tool(tool_ctx, "lookup_order", {"order_number": "SG-1001"})
    _verify_alice(tool_ctx)
    run_tool(tool_ctx, "lookup_order", {"order_number": "SG-1001"})
    logs = seeded_session.scalars(select(ToolCallLog).order_by(ToolCallLog.id)).all()
    assert [row.tool_name for row in logs] == [
        "lookup_order",
        "verify_identity",
        "lookup_order",
    ]
    assert logs[0].allowed is False
    assert logs[2].allowed is True
    assert logs[0].created_at is not None
