"""Generated from backend/src/domain/types.go by scripts/generate_domain.py."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from .base import DomainModel


class OrderItem(DomainModel):
    order_item_id: str
    product_id: str
    sku_id: str | None = Field(default=None)
    name: str
    image_url: str
    price: str
    quantity: int
    merchant_id: str
    merchant_name: str


class Order(DomainModel):
    order_id: str
    order_no: str
    account_id: str
    merchant_id: str
    merchant_name: str
    status: str
    total_amount: str
    discount_amount: str
    pay_amount: str
    payment_deadline_at: datetime | None = Field(default=None)
    paid_at: datetime | None = Field(default=None)
    closed_at: datetime | None = Field(default=None)
    completed_at: datetime | None = Field(default=None)
    cancel_reason: str | None = Field(default=None)
    items: list[OrderItem]
    created_at: datetime
    updated_at: datetime


class Payment(DomainModel):
    payment_id: str
    order_id: str
    account_id: str
    amount: str
    status: str
    method: str
    transaction_no: str | None = Field(default=None)
    expires_at: datetime
    paid_at: datetime | None = Field(default=None)
    created_at: datetime
    updated_at: datetime
