"""Typed outputs used by the agent and its reviewer handoff."""

from typing import Literal

from pydantic import BaseModel, Field


class AgentDraft(BaseModel):
    """Fields drafted by the model; factual handoff data is assembled separately."""

    answer: str = Field(min_length=1, max_length=2000)
    confidence: float = Field(ge=0, le=1)
    escalate: bool
    customer_issue: str = Field(min_length=1, max_length=500)
    recommended_next_step: str = Field(min_length=1, max_length=300)
    open_questions: list[str] = Field(default_factory=list, max_length=8)


class HandoffCustomer(BaseModel):
    id: int | None
    verified: bool
    verification_method: str | None


class HandoffSource(BaseModel):
    document: str
    section: str
    snippet: str


class HandoffAction(BaseModel):
    tool_name: str
    summary: str
    timestamp: str


class HandoffSummary(BaseModel):
    escalation_reason: str
    decision_needed: str
    customer: HandoffCustomer
    customer_issue: str
    actions_taken: list[HandoffAction]
    actions_not_taken: list[str]
    sources: list[HandoffSource]
    agent_confidence: float = Field(ge=0, le=1)
    recommended_next_step: str
    open_questions: list[str]


class AgentTurn(BaseModel):
    answer: str
    outcome: Literal["resolve", "escalate"]
    confidence: float = Field(ge=0, le=1)
    handoff: HandoffSummary | None = None
    needs_verification: bool = False
