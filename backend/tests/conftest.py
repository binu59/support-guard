import pytest
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import Conversation
from app.db.seed import SEED_NOW, seed_customers_and_orders
from app.db.session import get_engine, get_session_factory, reset_engine
from app.tools.context import ToolContext


@pytest.fixture()
def db_session() -> Session:
    reset_engine()
    get_engine("sqlite:///:memory:")
    Base.metadata.create_all(get_engine())
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
        reset_engine()


@pytest.fixture()
def seeded_session(db_session: Session) -> Session:
    seed_customers_and_orders(db_session)
    db_session.commit()
    return db_session


@pytest.fixture()
def conversation(seeded_session: Session) -> Conversation:
    row = Conversation()
    seeded_session.add(row)
    seeded_session.commit()
    seeded_session.refresh(row)
    return row


@pytest.fixture()
def tool_ctx(seeded_session: Session, conversation: Conversation) -> ToolContext:
    return ToolContext(
        session=seeded_session,
        conversation_id=conversation.id,
        now=SEED_NOW,
    )
