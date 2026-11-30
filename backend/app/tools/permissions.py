"""Server-side permission checks. The LLM cannot override these."""

from __future__ import annotations

from dataclasses import dataclass

from app.db.models import Conversation, Order, OrderStatus

WRITABLE_ADDRESS_STATUSES = {OrderStatus.PENDING.value, OrderStatus.PROCESSING.value}
GENERIC_ORDER_MISS = "No matching order was found for this account."
NEED_VERIFY = "Identity verification is required before order details or changes are allowed."


@dataclass(frozen=True)
class PermissionDecision:
    allowed: bool
    code: str
    message: str


def require_verified(conversation: Conversation) -> PermissionDecision:
    if conversation.verified and conversation.customer_id is not None:
        return PermissionDecision(True, "ok", "verified")
    return PermissionDecision(False, "not_verified", NEED_VERIFY)


def can_access_order(conversation: Conversation, order: Order | None) -> PermissionDecision:
    verified = require_verified(conversation)
    if not verified.allowed:
        return verified
    # Same generic miss for missing rows and other customers — no existence leak.
    if order is None or order.customer_id != conversation.customer_id:
        return PermissionDecision(False, "order_not_found", GENERIC_ORDER_MISS)
    return PermissionDecision(True, "ok", "ok")


def can_change_address(conversation: Conversation, order: Order | None) -> PermissionDecision:
    access = can_access_order(conversation, order)
    if not access.allowed:
        return access
    assert order is not None
    if order.status not in WRITABLE_ADDRESS_STATUSES:
        return PermissionDecision(
            False,
            "address_change_not_permitted",
            "Address changes are only allowed before an order ships. This order cannot be updated by the agent.",
        )
    return PermissionDecision(True, "ok", "ok")
