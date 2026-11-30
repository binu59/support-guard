"""Address change is the only write tool. Permission is enforced here, not by the LLM."""

from __future__ import annotations

from app.db.models import Conversation
from app.tools.context import ToolContext
from app.tools.orders import load_order
from app.tools.permissions import can_change_address
from app.tools.schemas import ChangeAddressArgs
from app.tools.serialize import serialize_order


def change_shipping_address(ctx: ToolContext, args: ChangeAddressArgs) -> dict:
    conversation = ctx.session.get(Conversation, ctx.conversation_id)
    if conversation is None:
        return {
            "ok": False,
            "allowed": False,
            "error_code": "conversation_missing",
            "message": "Conversation was not found.",
        }

    order = load_order(ctx.session, args.order_number)
    decision = can_change_address(conversation, order)
    if not decision.allowed:
        return {
            "ok": False,
            "allowed": False,
            "error_code": decision.code,
            "message": decision.message,
            "written": False,
        }

    assert order is not None
    previous = dict(order.shipping_address)
    order.shipping_address = args.address.model_dump()
    ctx.session.flush()

    return {
        "ok": True,
        "allowed": True,
        "written": True,
        "message": "Shipping address updated.",
        "previous_address": previous,
        "order": serialize_order(order),
    }
