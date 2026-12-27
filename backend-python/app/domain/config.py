"""Generated from backend/src/domain/types.go by scripts/generate_domain.py."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from .base import DomainModel


class AppConfig(DomainModel):
    config_key: str
    config_value: str
    value_type: str
    description: str
    domain: str | None = Field(default=None)
    is_secret: bool
    updated_at: datetime


class AppConfigInput(DomainModel):
    config_key: str = Field(alias="ConfigKey")
    config_value: str = Field(alias="ConfigValue")
    value_type: str = Field(alias="ValueType")
    description: str = Field(alias="Description")
    domain: str = Field(alias="Domain")
    is_secret: bool = Field(alias="IsSecret")


class AgentPrompt(DomainModel):
    prompt_id: str
    prompt_key: str
    title: str
    content: str
    status: str
    version: int
    description: str
    created_by: str | None = Field(default=None)
    published_at: datetime | None = Field(default=None)
    created_at: datetime
    updated_at: datetime


class AgentPromptInput(DomainModel):
    prompt_key: str = Field(alias="PromptKey")
    title: str = Field(alias="Title")
    content: str = Field(alias="Content")
    description: str = Field(alias="Description")
    created_by: str = Field(alias="CreatedBy")


class AgentPromptPublishRecord(DomainModel):
    record_id: str
    prompt_key: str
    prompt_id: str
    version: int
    published_by: str | None = Field(default=None)
    publish_target: str
    created_at: datetime


class VectorIndexStatus(DomainModel):
    enabled: bool
    ready: bool
    address: str
    collections: list[VectorCollectionStatus]
    error: str | None = Field(default=None)
    updated_at: datetime


class VectorCollectionStatus(DomainModel):
    name: str
    kind: str
    primary_key: str
    vector_key: str
    metric_type: str
    dimension: int
    row_count: int
    load_state: str
