"""HTTP endpoints for customer chat, verification, and reviewer workflow."""

from __future__ import annotations

import logging
from functools import lru_cache
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.agent.schemas import AgentTurn
from app.agent.service import SupportAgent
from app.api.schemas import (
    ChatRequest,
    ChatResponse,
    ConversationResponse,
    EscalationDetail,
    EscalationListItem,
    ReviewerDecisionRequest,
    ReviewerDecisionResponse,
    ReviewerDecisionView,
    TranscriptMessage,
    VerifyRequest,
    VerifyResponse,
)
from app.db.models import (
    Conversation,
    ConversationStatus,
    Escalation,
    EscalationStatus,
    Message,
    MessageRole,
    ReviewerDecision,
)
from app.db.session import get_session
from app.tools.context import ToolContext
from app.tools.registry import run_verification

logger = logging.getLogger(__name__)
router = APIRouter()


@lru_cache(maxsize=1)
def get_agent() -> SupportAgent:
    """Reuse the Groq client and its connection pool across requests."""
    return SupportAgent()


@router.post(
    "/conversations",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_conversation(db: Session = Depends(get_session)) -> ConversationResponse:
    conversation = Conversation()
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return ConversationResponse(
        conversation_id=conversation.id,
        status=conversation.status,
    )


@router.post("/verify", response_model=VerifyResponse)
def verify_customer(
    request: VerifyRequest,
    db: Session = Depends(get_session),
) -> VerifyResponse:
    conversation = _load_conversation(db, request.conversation_id)
    if conversation.status == ConversationStatus.ESCALATED.value:
        raise HTTPException(status_code=409, detail="This conversation is with a human reviewer.")

    result = run_verification(
        ToolContext(session=db, conversation_id=conversation.id),
        {"email": request.email, "order_number": request.order_number},
    )
    db.commit()
    return VerifyResponse(verified=bool(result.get("verified")), message=result["message"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    db: Session = Depends(get_session),
    agent: SupportAgent = Depends(get_agent),
) -> ChatResponse:
    conversation = _load_conversation(db, request.conversation_id)
    request_id = uuid4().hex
    if conversation.status == ConversationStatus.ESCALATED.value:
        raise HTTPException(status_code=409, detail="This conversation is with a human reviewer.")

    prior_messages = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at, Message.id)
    ).all()
    history = [
        {
            "role": "user" if message.role == MessageRole.CUSTOMER.value else "assistant",
            "content": message.content,
        }
        for message in prior_messages
        if message.role in {MessageRole.CUSTOMER.value, MessageRole.AGENT.value}
    ]

    db.add(
        Message(
            conversation_id=conversation.id,
            role=MessageRole.CUSTOMER.value,
            content=request.message,
        )
    )
    try:
        turn = agent.respond(
            ToolContext(
                session=db,
                conversation_id=conversation.id,
                request_id=request_id,
            ),
            request.message,
            history,
        )
        return _persist_agent_turn(db, conversation, turn)
    except Exception as exc:
        db.rollback()
        logger.exception(
            "Chat request failed for conversation %s (request_id=%s)",
            conversation.id,
            request_id,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The support agent could not complete this request. Please try again.",
        ) from exc


@router.get("/escalations", response_model=list[EscalationListItem])
def list_escalations(
    db: Session = Depends(get_session),
) -> list[EscalationListItem]:
    escalations = db.scalars(
        select(Escalation)
        .where(Escalation.status == EscalationStatus.PENDING.value)
        .order_by(Escalation.created_at.desc(), Escalation.id.desc())
    ).all()
    return [_escalation_list_item(item) for item in escalations]


@router.get("/escalations/{escalation_id}", response_model=EscalationDetail)
def get_escalation(
    escalation_id: int,
    db: Session = Depends(get_session),
) -> EscalationDetail:
    escalation = db.scalar(
        select(Escalation)
        .options(
            selectinload(Escalation.conversation).selectinload(Conversation.messages),
            selectinload(Escalation.decisions),
        )
        .where(Escalation.id == escalation_id)
    )
    if escalation is None:
        raise HTTPException(status_code=404, detail="Escalation not found.")
    conversation = escalation.conversation
    return EscalationDetail(
        **_escalation_list_item(escalation).model_dump(),
        conversation_id=conversation.id,
        transcript=[
            TranscriptMessage(
                role=message.role,
                content=message.content,
                created_at=message.created_at.isoformat(),
            )
            for message in sorted(conversation.messages, key=lambda row: (row.created_at, row.id))
        ],
        reviewer_decisions=[
            ReviewerDecisionView(
                decision=decision.decision,
                reason=decision.reason,
                edited_text=decision.edited_text,
                created_at=decision.created_at.isoformat(),
            )
            for decision in sorted(escalation.decisions, key=lambda row: (row.created_at, row.id))
        ],
    )


@router.post(
    "/escalations/{escalation_id}/decision",
    response_model=ReviewerDecisionResponse,
)
def decide_escalation(
    escalation_id: int,
    request: ReviewerDecisionRequest,
    db: Session = Depends(get_session),
) -> ReviewerDecisionResponse:
    escalation = db.scalar(
        select(Escalation)
        .where(Escalation.id == escalation_id)
        .with_for_update()
    )
    if escalation is None:
        raise HTTPException(status_code=404, detail="Escalation not found.")
    if escalation.status != EscalationStatus.PENDING.value:
        raise HTTPException(status_code=409, detail="A decision has already been recorded.")

    decision = ReviewerDecision(
        escalation_id=escalation.id,
        decision=request.decision,
        reason=request.reason,
        edited_text=request.edited_text,
    )
    escalation.status = EscalationStatus.DECIDED.value
    db.add(decision)
    db.commit()
    db.refresh(decision)
    return ReviewerDecisionResponse(
        escalation_id=escalation.id,
        decision_id=decision.id,
        decision=decision.decision,
        status=escalation.status,
    )


def _persist_agent_turn(
    db: Session,
    conversation: Conversation,
    turn: AgentTurn,
) -> ChatResponse:
    escalation_id: int | None = None
    if turn.outcome == "escalate":
        if turn.handoff is None:
            raise ValueError("Escalated agent turn is missing its handoff summary.")
        escalation = Escalation(
            conversation_id=conversation.id,
            status=EscalationStatus.PENDING.value,
            escalation_reason=turn.handoff.escalation_reason,
            decision_needed=turn.handoff.decision_needed,
            handoff=turn.handoff.model_dump(mode="json"),
            agent_confidence=turn.confidence,
        )
        db.add(escalation)
        conversation.status = ConversationStatus.ESCALATED.value
        db.flush()
        escalation_id = escalation.id
    else:
        conversation.status = ConversationStatus.RESOLVED.value

    db.add(
        Message(
            conversation_id=conversation.id,
            role=MessageRole.AGENT.value,
            content=turn.answer,
        )
    )
    db.commit()
    return ChatResponse(
        conversation_id=conversation.id,
        answer=turn.answer,
        outcome=turn.outcome,
        confidence=turn.confidence,
        escalation_id=escalation_id,
        needs_verification=turn.needs_verification,
    )


def _load_conversation(db: Session, conversation_id: int) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conversation


def _escalation_list_item(escalation: Escalation) -> EscalationListItem:
    return EscalationListItem(
        id=escalation.id,
        status=escalation.status,
        escalation_reason=escalation.escalation_reason,
        decision_needed=escalation.decision_needed,
        handoff=escalation.handoff,
        created_at=escalation.created_at.isoformat(),
    )
