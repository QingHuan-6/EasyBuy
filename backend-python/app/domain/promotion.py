"""Generated from backend/src/domain/types.go by scripts/generate_domain.py."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from .base import DomainModel


class PromotionRule(DomainModel):
    promotion_id: str
    name: str
    scope: str
    merchant_id: str | None = Field(default=None)
    product_id: str | None = Field(default=None)
    category_id: str | None = Field(default=None)
    type: str
    threshold_amount: str
    discount_amount: str
    discount_rate: str
    stackable: bool
    start_at: datetime
    end_at: datetime
    status: str
    created_at: datetime
    updated_at: datetime


class PromotionRuleInput(DomainModel):
    name: str
    scope: str
    merchant_id: str | None = Field(default=None)
    product_id: str | None = Field(default=None)
    category_id: str | None = Field(default=None)
    type: str
    threshold_amount: str
    discount_amount: str
    discount_rate: str
    stackable: bool
    start_at: str | None = Field(default=None)
    end_at: str | None = Field(default=None)
    status: str


class Coupon(DomainModel):
    coupon_id: str
    name: str
    scope: str
    merchant_id: str | None = Field(default=None)
    type: str
    threshold_amount: str
    discount_amount: str
    total_count: int
    claimed_count: int
    per_user_limit: int
    start_at: datetime
    end_at: datetime
    status: str
    created_at: datetime
    updated_at: datetime


class UserCoupon(DomainModel):
    user_coupon_id: str
    coupon_id: str
    account_id: str
    status: str
    order_id: str | None = Field(default=None)
    claimed_at: datetime
    used_at: datetime | None = Field(default=None)
    coupon: Coupon
