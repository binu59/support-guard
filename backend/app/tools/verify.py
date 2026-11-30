"""Deterministic identity check: email + order number must match the database."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Conversation, Customer, Order
from app.tools.context import ToolContext
from app.tools.schemas import VerifyIdentityArgs

VERIFY_FAIL_MESSAGE = (
    "We could not verify this email and order number. Check both and try again."
)


def find_order_for_email(session: Session, email: str, order_number: str) -> Order | None:
    stmt = (
        select(Order)
        .join(Customer)
        .where(Customer.email == email, Order.order_number == order_number)
    )
    return session.scalar(stmt)


def verify_identity(ctx: ToolContext, args: VerifyIdentityArgs) -> dict:
    conversation = ctx.session.get(Conversation, ctx.conversation_id)
    if conversation is None:
        return {
            "ok": False,
            "allowed": False,
            "error_code": "conversation_missing",
            "message": "Conversation was not found.",
            "verified": False,
        }

    order = find_order_for_email(ctx.session, args.email, args.order_number)
    if order is None:
        return {
            "ok": False,
            "allowed": False,
            "error_code": "verification_failed",
            "message": VERIFY_FAIL_MESSAGE,
            "verified": False,
        }

    if (
        conversation.verified
        and conversation.customer_id is not None
        and conversation.customer_id != order.customer_id
    ):
        return {
            "ok": False,
            "allowed": False,
            "error_code": "verification_conflict",
            "message": VERIFY_FAIL_MESSAGE,
            "verified": False,
        }

    conversation.customer_id = order.customer_id
    conversation.verified = True
    conversation.verification_method = "email_and_order_number"
    conversation.verified_order_number = order.order_number
    ctx.session.flush()

    return {
        "ok": True,
        "allowed": True,
        "verified": True,
        "verification_method": conversation.verification_method,
        "customer_id": conversation.customer_id,
        "order_number": order.order_number,
        "message": "Customer verified.",
    }
