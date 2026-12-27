"""Generated from backend/src/domain/types.go by scripts/generate_domain.py."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from .base import DomainModel


class Attachment(DomainModel):
    attachment_id: str
    file_id: str | None = Field(default=None)
    type: str
    url: str | None = Field(default=None)
    name: str | None = Field(default=None)
    object_key: str | None = Field(default=None)


class StoredFile(DomainModel):
    file_id: str
    account_id: str | None = Field(default=None)
    object_key: str
    url: str
    mime_type: str
    size_bytes: int
    content_hash: str
    storage_provider: str
    source_url: str | None = Field(default=None)
    created_at: datetime


class StoredFileInput(DomainModel):
    file_id: str = Field(alias="FileID")
    account_id: str = Field(alias="AccountID")
    object_key: str = Field(alias="ObjectKey")
    url: str = Field(alias="URL")
    mime_type: str = Field(alias="MimeType")
    size_bytes: int = Field(alias="SizeBytes")
    content_hash: str = Field(alias="ContentHash")
    storage_provider: str = Field(alias="StorageProvider")
    source_url: str = Field(alias="SourceURL")
