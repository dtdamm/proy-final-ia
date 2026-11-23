"""HTTP API models. Field names follow the contract in docs/build-brief.md exactly."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

Mode = Literal["chat", "single"]


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    mode: Mode
    conversation_id: UUID | None = None


class Citation(BaseModel):
    chunk_id: str
    section: str
    page: int
    text: str


class StageLatency(BaseModel):
    retrieval: int = 0
    rerank: int = 0
    generation: int = 0
    total: int = 0


class Metrics(BaseModel):
    model: str
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: StageLatency


class AskResponse(BaseModel):
    conversation_id: UUID
    turn_id: UUID
    answer: str
    unanswerable: bool
    cached: bool
    citations: list[Citation]
    metrics: Metrics


class ConversationTurn(BaseModel):
    turn_id: UUID
    question: str
    answer: str | None
    citations: list[Citation]
    created_at: datetime


class ConversationOut(BaseModel):
    id: UUID
    mode: Mode
    turns: list[ConversationTurn]
