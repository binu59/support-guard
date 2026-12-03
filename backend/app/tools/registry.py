"""Single entry point so every tool invocation is validated, authorized, and logged."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ValidationError

from app.db.models import Conversation
from app.tools.address import change_shipping_address
from app.tools.context import ToolContext
from app.tools.logging import log_tool_call
from app.tools.orders import list_customer_orders, lookup_order
from app.tools.policy_search import search_policies
from app.tools.returns import check_return_eligibility
from app.tools.schemas import (
    ChangeAddressArgs,
    CheckReturnEligibilityArgs,
    LookupOrderArgs,
    ListCustomerOrdersArgs,
    SearchPoliciesArgs,
    VerifyIdentityArgs,
)
from app.tools.permissions import NEED_VERIFY
from app.tools.verify import verify_identity

Handler = Callable[[ToolContext, Any], dict[str, Any]]

TOOL_HANDLERS: dict[str, tuple[type[BaseModel], Handler]] = {
    "lookup_order": (LookupOrderArgs, lookup_order),
    "list_customer_orders": (ListCustomerOrdersArgs, list_customer_orders),
    "check_return_eligibility": (CheckReturnEligibilityArgs, check_return_eligibility),
    "change_shipping_address": (ChangeAddressArgs, change_shipping_address),
    "search_policies": (SearchPoliciesArgs, search_policies),
}

# Groq tool schemas are derived from this list in Stage 3.
TOOL_NAMES = tuple(TOOL_HANDLERS.keys())
_ORDER_TOOLS = {
    "lookup_order",
    "list_customer_orders",
    "check_return_eligibility",
    "change_shipping_address",
}


def unknown_tool_result(name: str) -> dict[str, Any]:
    return {
        "ok": False,
        "allowed": False,
        "error_code": "unknown_tool",
        "message": f"Tool '{name}' is not available.",
    }


def run_verification(
    ctx: ToolContext,
    arguments: dict[str, Any] | None,
) -> dict[str, Any]:
    payload = dict(arguments or {})
    try:
        parsed = VerifyIdentityArgs.model_validate(payload)
        result = verify_identity(ctx, parsed)
    except ValidationError as exc:
        result = {
            "ok": False,
            "allowed": False,
            "error_code": "invalid_arguments",
            "message": "The verification details were incomplete or invalid.",
            "details": exc.errors(include_url=False),
            "verified": False,
        }
    allowed = result.get("allowed")
    if not isinstance(allowed, bool):
        allowed = bool(result.get("ok"))
        result["allowed"] = allowed
    log_tool_call(
        ctx.session,
        conversation_id=ctx.conversation_id,
        tool_name="verify_identity",
        arguments=payload,
        result=result,
        allowed=allowed,
    )
    return result


def run_tool(ctx: ToolContext, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
    payload = dict(arguments or {})
    spec = TOOL_HANDLERS.get(name)
    if spec is None:
        result = unknown_tool_result(name)
        log_tool_call(
            ctx.session,
            conversation_id=ctx.conversation_id,
            tool_name=name,
            arguments=payload,
            result=result,
            allowed=False,
        )
        return result

    if name in _ORDER_TOOLS:
        conversation = ctx.session.get(Conversation, ctx.conversation_id)
        if conversation is None:
            result = {
                "ok": False,
                "allowed": False,
                "error_code": "conversation_missing",
                "message": "Conversation was not found.",
            }
        elif not (
            conversation.verified
            and conversation.customer_id is not None
            and conversation.verified_order_number
        ):
            result = {
                "ok": False,
                "allowed": False,
                "status": "needs_verification",
                "error_code": "needs_verification",
                "message": NEED_VERIFY,
            }
            if name == "change_shipping_address":
                result["written"] = False
        else:
            result = None

        if result is not None:
            log_tool_call(
                ctx.session,
                conversation_id=ctx.conversation_id,
                tool_name=name,
                arguments=payload,
                result=result,
                allowed=False,
            )
            return result

    schema, handler = spec
    try:
        parsed = schema.model_validate(payload)
        result = handler(ctx, parsed)
    except ValidationError as exc:
        result = {
            "ok": False,
            "allowed": False,
            "error_code": "invalid_arguments",
            "message": "The tool arguments were incomplete or invalid.",
            "details": exc.errors(include_url=False),
        }
    except Exception:
        result = {
            "ok": False,
            "allowed": False,
            "error_code": "internal_error",
            "message": "The tool could not be executed.",
        }

    allowed = result.get("allowed")
    if not isinstance(allowed, bool):
        allowed = bool(result.get("ok"))
        result["allowed"] = allowed

    log_tool_call(
        ctx.session,
        conversation_id=ctx.conversation_id,
        tool_name=name,
        arguments=payload,
        result=result,
        allowed=allowed,
    )
    return result
