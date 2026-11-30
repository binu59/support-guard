"""Single entry point so every tool invocation is validated, authorized, and logged."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ValidationError

from app.tools.address import change_shipping_address
from app.tools.context import ToolContext
from app.tools.logging import log_tool_call
from app.tools.orders import lookup_order
from app.tools.policy_search import search_policies
from app.tools.returns import check_return_eligibility
from app.tools.schemas import (
    ChangeAddressArgs,
    CheckReturnEligibilityArgs,
    LookupOrderArgs,
    SearchPoliciesArgs,
    VerifyIdentityArgs,
)
from app.tools.verify import verify_identity

Handler = Callable[[ToolContext, Any], dict[str, Any]]

TOOL_HANDLERS: dict[str, tuple[type[BaseModel], Handler]] = {
    "verify_identity": (VerifyIdentityArgs, verify_identity),
    "lookup_order": (LookupOrderArgs, lookup_order),
    "check_return_eligibility": (CheckReturnEligibilityArgs, check_return_eligibility),
    "change_shipping_address": (ChangeAddressArgs, change_shipping_address),
    "search_policies": (SearchPoliciesArgs, search_policies),
}

# Groq tool schemas are derived from this list in Stage 3.
TOOL_NAMES = tuple(TOOL_HANDLERS.keys())


def unknown_tool_result(name: str) -> dict[str, Any]:
    return {
        "ok": False,
        "allowed": False,
        "error_code": "unknown_tool",
        "message": f"Tool '{name}' is not available.",
    }


def run_tool(ctx: ToolContext, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
    payload = arguments or {}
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
