"""Generated from backend/src/domain/types.go by scripts/generate_domain.py."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import Field

from .base import DomainModel


class AccountRole(str, Enum):
    USER = "user"
    MERCHANT = "merchant"
    ADMIN = "admin"


class Account(DomainModel):
    account_id: str
    username: str
    display_name: str
    avatar_url: str | None = Field(default=None)
    phone: str | None = Field(default=None)
    email: str | None = Field(default=None)
    role: AccountRole
    merchant_id: str | None = Field(default=None)
    status: str | None = Field(default=None)
    created_at: datetime


class AccountCreateInput(DomainModel):
    username: str = Field(alias="Username")
    password_hash: str = Field(alias="PasswordHash", repr=False, exclude=True)
    display_name: str = Field(alias="DisplayName")
    avatar_url: str = Field(alias="AvatarURL")
    phone: str = Field(alias="Phone")
    email: str = Field(alias="Email")
    role: AccountRole = Field(alias="Role")
    merchant_id: str = Field(alias="MerchantID")
