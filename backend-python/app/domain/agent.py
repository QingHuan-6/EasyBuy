"""Generated from backend/src/domain/types.go by scripts/generate_domain.py."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import Field

from .base import DomainModel
from .cart import Cart
from .knowledge import Citation
from .order import Order
from .product import ProductCard


class RunStatus(str, Enum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELED = "canceled"


class AgentRun(DomainModel):
    run_id: str
    session_id: str
    message_id: str
    account_id: str | None = Field(default=None)
    status: RunStatus
    trace_id: str
    query_title: str | None = Field(default=None)
    created_at: datetime
    updated_at: datetime
    content: str
    blocks: list[AgentBlock] | None = Field(default=None)
    followups: list[str] | None = Field(default=None)
    segments: list[AgentSegment] | None = Field(default=None)


class AgentSegment(DomainModel):
    type: str
    text: str | None = Field(default=None)
    block: AgentBlock | None = Field(default=None)
    thought: ThoughtStep | None = Field(default=None)


class ThoughtStep(DomainModel):
    id: str
    title: str
    status: str
    summary: str | None = Field(default=None)
    detail: str | None = Field(default=None)
    products: list[ProductCard] | None = Field(default=None)
    order: int | None = Field(default=None)


class AgentTraceEvent(DomainModel):
    trace_event_id: str
    run_id: str
    trace_id: str
    account_id: str | None = Field(default=None)
    stage: str
    event_type: str
    model: str | None = Field(default=None)
    status: str
    duration_ms: int | None = Field(default=None)
    error: str | None = Field(default=None)
    metadata_json: str | None = Field(default=None)
    created_at: datetime


class AgentTraceInput(DomainModel):
    run_id: str = Field(alias="RunID")
    trace_id: str = Field(alias="TraceID")
    account_id: str = Field(alias="AccountID")
    stage: str = Field(alias="Stage")
    event_type: str = Field(alias="EventType")
    model: str = Field(alias="Model")
    status: str = Field(alias="Status")
    duration_ms: int = Field(alias="DurationMS")
    error: str = Field(alias="Error")
    metadata_json: str = Field(alias="MetadataJSON")


class AgentBlock(DomainModel):
    type: str
    title: str | None = Field(default=None)
    product: ProductCard | None = Field(default=None)
    product_ids: list[str] | None = Field(default=None)
    citation: Citation | None = Field(default=None)
    chunk_ids: list[str] | None = Field(default=None)
    content: str | None = Field(default=None)
    columns: list[str] | None = Field(default=None)
    rows: list[ComparisonRow] | None = Field(default=None)
    items: list[dict[str, Any]] | None = Field(default=None)
    summary: dict[str, Any] | None = Field(default=None)
    cart: Cart | None = Field(default=None)
    orders: list[Order] | None = Field(default=None)
    code: str | None = Field(default=None)
    message: str | None = Field(default=None)
    action: dict[str, Any] | None = Field(default=None)


class ComparisonRow(DomainModel):
    product_id: str = Field(alias="productId")
    values: list[str]


class SSEEvent(DomainModel):
    type: str
    run_id: str | None = Field(default=None)
    session_id: str | None = Field(default=None)
    user_message_id: str | None = Field(default=None)
    trace_id: str | None = Field(default=None)
    stage: str | None = Field(default=None)
    text: str | None = Field(default=None)
    delta: str | None = Field(default=None)
    block: AgentBlock | None = Field(default=None)
    part: AgentBlock | None = Field(default=None)
    step: ThoughtStep | None = Field(default=None)
    questions: list[str] | None = Field(default=None)
    code: str | None = Field(default=None)
    message: str | None = Field(default=None)
