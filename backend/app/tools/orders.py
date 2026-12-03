from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.db.models import Conversation, Order
from app.tools.context import ToolContext
from app.tools.permissions import can_access_order
from app.tools.schemas import ListCustomerOrdersArgs, LookupOrderArgs
from app.tools.serialize import serialize_order


def load_order(session, order_number: str) -> Order | None:
    stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.customer))
        .where(Order.order_number == order_number)
    )
    return session.scalar(stmt)


def lookup_order(ctx: ToolContext, args: LookupOrderArgs) -> dict:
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
    return {
        "ok": True,
        "allowed": True,
        "message": "Order found.",
        "order": serialize_order(order),
    }


def list_customer_orders(
    ctx: ToolContext,
    _: ListCustomerOrdersArgs,
) -> dict:
    conversation = ctx.session.get(Conversation, ctx.conversation_id)
    if conversation is None:
        return {
            "ok": False,
            "allowed": False,
            "error_code": "conversation_missing",
            "message": "Conversation was not found.",
        }
    if not conversation.verified or conversation.customer_id is None:
        return {
            "ok": False,
            "allowed": False,
            "status": "needs_verification",
            "error_code": "needs_verification",
            "message": "Identity verification is required before listing orders.",
        }

    orders = ctx.session.scalars(
        select(Order)
        .where(Order.customer_id == conversation.customer_id)
        .order_by(Order.ordered_at.desc(), Order.id.desc())
    ).all()
    return {
        "ok": True,
        "allowed": True,
        "orders": [
            {
                "order_number": order.order_number,
                "status": order.status,
                "ordered_at": order.ordered_at.isoformat(),
            }
            for order in orders
        ],
    }
