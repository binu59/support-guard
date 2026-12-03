"""Deterministic form-only verification gate for customer chat."""

from dataclasses import dataclass
import re

from app.db.models import Conversation

VERIFICATION_GUIDANCE = (
    "Please enter your email and order number in the 'Verify your order' form beside "
    "the chat, not in chat messages, before asking about order-specific details."
)

_EMAIL = re.compile(r"\b[^\s@]+@[^\s@]+\.[^\s@]+\b")
_ORDER_NUMBER = re.compile(r"\bSG\s*-?\s*\d+\b", re.IGNORECASE)
_ORDER_SPECIFIC = re.compile(
    r"\b(?:my (?:order|parcel|package|shipment)|"
    r"this (?:order|parcel|package|shipment)|"
    r"return eligibility (?:of|for) (?:my|this|the) "
    r"(?:order|parcel|package|shipment|item)|"
    r"eligible for (?:a )?return (?:on|for) (?:my|this|the) "
    r"(?:order|parcel|package|shipment|item)|"
    r"can i return (?:this|my|the (?:order|parcel|package|item))|"
    r"order status|track my order|change my address)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class VerificationGateResult:
    needs_verification: bool
    reason: str | None = None


def evaluate_verification_gate(
    conversation: Conversation,
    user_message: str,
) -> VerificationGateResult:
    if (
        conversation.verified
        and conversation.customer_id is not None
        and conversation.verified_order_number
    ):
        return VerificationGateResult(needs_verification=False)
    if _EMAIL.search(user_message) or _ORDER_NUMBER.search(user_message):
        return VerificationGateResult(needs_verification=True, reason="identity_in_chat")
    if _ORDER_SPECIFIC.search(user_message):
        return VerificationGateResult(
            needs_verification=True,
            reason="order_specific_request",
        )
    return VerificationGateResult(needs_verification=False)
