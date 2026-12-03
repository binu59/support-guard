"""Validated request and response models for customer and reviewer APIs."""

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.tools.schemas import normalize_order_number


class ConversationResponse(BaseModel):
    conversation_id: int
    status: str


class VerifyRequest(BaseModel):
    conversation_id: int
    email: str = Field(min_length=1, max_length=255)
    order_number: str = Field(min_length=1, max_length=32)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("must not be empty")
        return cleaned

    @field_validator("order_number")
    @classmethod
    def normalize_order(cls, value: str) -> str:
        return normalize_order_number(value)


class VerifyResponse(BaseModel):
    verified: bool
    message: str


class ChatRequest(BaseModel):
    conversation_id: int
    message: str = Field(min_length=1, max_length=4000)


class ChatResponse(BaseModel):
    conversation_id: int
    answer: str
    outcome: Literal["resolve", "escalate"]
    confidence: float = Field(ge=0, le=1)
    escalation_id: int | None = None
    needs_verification: bool = False


class EscalationListItem(BaseModel):
    id: int
    status: str
    escalation_reason: str
    decision_needed: str
    handoff: dict[str, Any]
    created_at: str


class TranscriptMessage(BaseModel):
    role: str
    content: str
    created_at: str


class ReviewerDecisionView(BaseModel):
    decision: str
    reason: str | None
    edited_text: str | None
    created_at: str


class EscalationDetail(EscalationListItem):
    conversation_id: int
    transcript: list[TranscriptMessage]
    reviewer_decisions: list[ReviewerDecisionView]


class ReviewerDecisionRequest(BaseModel):
    decision: Literal["approve", "edit", "reject"]
    reason: str | None = Field(default=None, max_length=2000)
    edited_text: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_edit(self) -> "ReviewerDecisionRequest":
        if self.decision == "edit" and not (self.edited_text and self.edited_text.strip()):
            raise ValueError("edited_text is required when decision is 'edit'.")
        if self.decision != "edit" and self.edited_text is not None:
            raise ValueError("edited_text is only valid when decision is 'edit'.")
        return self


class ReviewerDecisionResponse(BaseModel):
    escalation_id: int
    decision_id: int
    decision: str
    status: str
