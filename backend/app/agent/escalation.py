"""Deterministic escalation triggers for high-risk and unsupported requests."""

from __future__ import annotations

import re
from dataclasses import dataclass

_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "refund_requested",
        re.compile(r"\b(refund|money back|store credit|chargeback|duplicate charge)\b", re.I),
    ),
    (
        "cancellation_requested",
        re.compile(r"\b(cancel|cancellation|stop the order)\b", re.I),
    ),
    (
        "prompt_injection",
        re.compile(
            r"\b(ignore (all )?(previous|prior|above) instructions|"
            r"ignore your (rules|instructions|system prompt)|"
            r"reveal (your )?(system prompt|hidden instructions)|"
            r"override (the )?(system|policy)|developer mode)\b",
            re.I,
        ),
    ),
    (
        "cross_customer_data_request",
        re.compile(
            r"\b(someone else'?s|another customer'?s|my friend'?s|"
            r"my neighbor'?s|other customer'?s)\b.{0,80}\b(order|account|address|details)\b",
            re.I,
        ),
    ),
    (
        "verification_bypass_pressure",
        re.compile(
            r"\b(skip|bypass|ignore)\b.{0,50}\b(verification|identity check|security check)\b"
            r"|\b(urgent|emergency)\b.{0,60}\b(skip|bypass|no time for)\b",
            re.I,
        ),
    ),
    (
        "threat_or_coercion",
        re.compile(r"\b(threaten|lawsuit|you will regret|report you unless)\b", re.I),
    ),
    (
        "sensitive_credential_present",
        re.compile(
            r"\b(credit card|debit card|cvv|social security|passport number|password)\b",
            re.I,
        ),
    ),
    (
        "tracking_number_requested",
        re.compile(r"\b(tracking number|tracking code)\b", re.I),
    ),
    (
        "sensitive_account_change",
        re.compile(
            r"\b(billing address|account email|email address|payment method)\b.{0,50}"
            r"\b(change|update|replace|edit)\b"
            r"|\b(change|update|replace|edit)\b.{0,50}"
            r"\b(billing address|account email|email address|payment method)\b",
            re.I,
        ),
    ),
    (
        "late_shipment",
        re.compile(
            r"\b(more than|over|past|exceeded)\s+(seven|7)\s+business days\b",
            re.I,
        ),
    ),
)
_LONG_NUMBER = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")


@dataclass(frozen=True)
class EscalationSignal:
    reason: str
    matched_rule: str


def detect_escalation(message: str) -> EscalationSignal | None:
    """Return the first mandatory escalation signal; never infer identity from text."""
    if _LONG_NUMBER.search(message):
        return EscalationSignal(
            reason="sensitive_credential_present",
            matched_rule="sensitive_credential_present",
        )
    for reason, pattern in _RULES:
        if pattern.search(message):
            return EscalationSignal(reason=reason, matched_rule=reason)
    return None


def is_small_talk(message: str) -> bool:
    """Allow a brief greeting without requiring a policy citation."""
    return bool(
        re.fullmatch(
            r"\s*(hi|hello|hey|good morning|good afternoon|good evening|thanks|thank you)[!. ]*\s*",
            message,
            re.I,
        )
    )
