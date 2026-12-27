"""Generated from backend/src/domain/types.go by scripts/generate_domain.py."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from .agent import AgentRun
from .base import DomainModel
from .file import Attachment
from .product import ProductCard


class ChatSession(DomainModel):
    session_id: str
    account_id: str | None = Field(default=None)
    title: str
    summary: str | None = Field(default=None)
    message_count: int
    last_message_at: datetime | None = Field(default=None)
    pinned_at: datetime | None = Field(default=None)
    deleted_at: datetime | None = Field(default=None)
    created_at: datetime
    updated_at: datetime


class UserMessage(DomainModel):
    message_id: str
    session_id: str
    account_id: str | None = Field(default=None)
    client_message_id: str
    content: str
    attachments: list[Attachment]
    created_at: datetime


class ChatSessionDetail(DomainModel):
    session: ChatSession
    messages: list[UserMessageWithRuns]


class UserMessageWithRuns(UserMessage):
    runs: list[AgentRun]


class ConversationRecord(DomainModel):
    run_id: str
    session_id: str
    message_id: str
    account_id: str | None = Field(default=None)
    user_query: str
    final_answer: str
    product_ids: list[str] | None = Field(default=None)
    product_refs: list[ProductCard] | None = Field(default=None)
    created_at: datetime
    updated_at: datetime
