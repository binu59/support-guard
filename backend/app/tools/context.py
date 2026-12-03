from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models import utcnow


@dataclass
class ToolContext:
    session: Session
    conversation_id: int
    now: datetime | None = None
    request_id: str | None = None

    def as_of(self) -> datetime:
        return self.now or utcnow()
