"""Generated from backend/src/domain/types.go by scripts/generate_domain.py."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field

from .base import DomainModel


class Citation(DomainModel):
    chunk_id: str = Field(alias="chunkId")
    title: str
    snippet: str
    source: str | None = Field(default=None)


class KnowledgeDocument(DomainModel):
    document_id: str
    merchant_id: str
    title: str
    doc_type: str
    status: str
    chunk_count: int
    source_url: str | None = Field(default=None)
    content_hash: str | None = Field(default=None)
    created_at: datetime


class KnowledgeDocumentInput(DomainModel):
    merchant_id: str
    title: str
    doc_type: str
    content: str
    source_url: str | None = Field(default=None)
    content_hash: str | None = Field(default=None)
    metadata: dict[str, Any] | None = Field(default=None)
    force_reindex: bool | None = Field(default=None)


class UnstructuredIngestRequest(DomainModel):
    merchant_id: str | None = Field(default=None)
    title: str
    source_url: str | None = Field(default=None)
    source_type: str | None = Field(default=None)
    content: str | None = Field(default=None)
    html: str | None = Field(default=None)
    json_text: str | None = Field(default=None)
    metadata: dict[str, Any] | None = Field(default=None)
    force_reindex: bool | None = Field(default=None)


class UnstructuredIngestResult(DomainModel):
    document: KnowledgeDocument
    duplicate: bool
    text_runes: int
