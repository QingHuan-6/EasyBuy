"""Generated from backend/src/domain/types.go by scripts/generate_domain.py."""

from __future__ import annotations

from pydantic import Field

from .base import DomainModel


class CartItem(DomainModel):
    cart_item_id: str = Field(alias="cartItemId")
    product_id: str = Field(alias="productId")
    sku_id: str | None = Field(default=None, alias="skuId")
    name: str
    image_url: str = Field(alias="imageUrl")
    price: str
    quantity: int
    selected: bool
    stock_status: str = Field(alias="stockStatus")
    merchant_id: str = Field(alias="merchantId")
    merchant_name: str = Field(alias="merchantName")


class CartSummary(DomainModel):
    selected_count: int = Field(alias="selectedCount")
    total_amount: str = Field(alias="totalAmount")
    discount_amount: str = Field(alias="discountAmount")
    pay_amount: str = Field(alias="payAmount")


class Cart(DomainModel):
    items: list[CartItem]
    summary: CartSummary


class DiscountLine(DomainModel):
    type: str
    id: str
    name: str
    amount: str
    description: str | None = Field(default=None)


class DiscountPreview(DomainModel):
    total_amount: str
    discount_amount: str
    pay_amount: str
    lines: list[DiscountLine]
