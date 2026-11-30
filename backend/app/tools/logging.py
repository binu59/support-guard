from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.db.models import ToolCallLog


def log_tool_call(
    session: Session,
    *,
    conversation_id: int,
    tool_name: str,
    arguments: dict[str, Any],
    result: dict[str, Any],
    allowed: bool | None,
) -> ToolCallLog:
    row = ToolCallLog(
        conversation_id=conversation_id,
        tool_name=tool_name,
        arguments=arguments,
        result=result,
        allowed=allowed,
    )
    session.add(row)
    session.flush()
    return row
