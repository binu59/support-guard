"""Return eligibility is computed in code from policy rules + order dates."""

from __future__ import annotations

from datetime import datetime, timedelta

from app.db.models import Conversation, Order, OrderItem, OrderStatus
from app.tools.context import ToolContext
from app.tools.orders import load_order
from app.tools.permissions import can_access_order
from app.tools.schemas import CheckReturnEligibilityArgs


def _item_eligible(item: OrderItem, order: Order, as_of: datetime) -> tuple[bool, str]:
    if order.status != OrderStatus.DELIVERED.value:
        return False, f"Order status is '{order.status}', not delivered."
    if order.delivered_at is None:
        return False, "Delivery date is missing, so a return window cannot be computed."
    if item.sku.upper().startswith("FS-"):
        return False, "Item is final sale and is not eligible for return."
    deadline = order.delivered_at + timedelta(days=item.return_window_days)
    if as_of > deadline:
        return False, "The return window has closed."
    if item.return_window_days <= 0:
        return False, "This item has no return window."
    return True, "Within the return window and not final sale."


def check_return_eligibility(ctx: ToolContext, args: CheckReturnEligibilityArgs) -> dict:
    conversation = ctx.session.get(Conversation, ctx.conversation_id)
    if conversation is None:
        return {
            "ok": False,
            "allowed": False,
            "error_code": "conversation_missing",
            "message": "Conversation was not found.",
        }

    order = load_order(ctx.session, args.order_number)
    decision = can_access_order(conversation, order)
    if not decision.allowed:
        return {
            "ok": False,
            "allowed": False,
            "error_code": decision.code,
            "message": decision.message,
        }

    assert order is not None
    items = list(order.items)
    if args.sku:
        items = [item for item in items if item.sku.upper() == args.sku]
        if not items:
            return {
                "ok": False,
                "allowed": True,
                "error_code": "sku_not_on_order",
                "message": "That SKU is not on this order.",
                "eligible": False,
            }

    as_of = ctx.as_of()
    item_results = []
    any_eligible = False
    for item in items:
        eligible, reason = _item_eligible(item, order, as_of)
        any_eligible = any_eligible or eligible
        item_results.append(
            {
                "sku": item.sku,
                "name": item.name,
                "eligible": eligible,
                "reason": reason,
                "return_window_days": item.return_window_days,
            }
        )

    return {
        "ok": True,
        "allowed": True,
        "eligible": any_eligible,
        "order_number": order.order_number,
        "order_status": order.status,
        "assessed_at": as_of.isoformat(),
        "items": item_results,
        "message": (
            "At least one item is eligible for a return assessment."
            if any_eligible
            else "No items on this order are eligible for return."
        ),
        "note": "The agent may only assess eligibility. Creating a return or refund requires a human.",
    }
