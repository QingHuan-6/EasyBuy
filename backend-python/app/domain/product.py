"""Generated from backend/src/domain/types.go by scripts/generate_domain.py."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from .base import DomainModel


class ProductCard(DomainModel):
    product_id: str = Field(alias="productId")
    sku_id: str | None = Field(default=None, alias="skuId")
    merchant_id: str = Field(alias="merchantId")
    merchant_name: str = Field(alias="merchantName")
    name: str
    brand: str
    category_id: str = Field(alias="categoryId")
    image_url: str = Field(alias="imageUrl")
    price: str
    market_price: str | None = Field(default=None, alias="marketPrice")
    stock_status: str = Field(alias="stockStatus")
    status: str | None = Field(default=None)
    tags: list[str]
    selling_points: list[str] = Field(alias="sellingPoints")
    recommend_reason: str = Field(alias="recommendReason")
    risk_notes: list[str] = Field(alias="riskNotes")


class Merchant(DomainModel):
    merchant_id: str = Field(alias="merchantId")
    name: str
    logo_url: str = Field(alias="logoUrl")
    description: str
    service_phone: str | None = Field(default=None, alias="servicePhone")
    status: str


class Category(DomainModel):
    category_id: str = Field(alias="categoryId")
    parent_id: str = Field(alias="parentId")
    name: str
    children: list[Category] | None = Field(default=None)


class ProductAttribute(DomainModel):
    key: str
    value: str
    unit: str | None = Field(default=None)


class ProductDetail(ProductCard):
    image_urls: list[str] = Field(alias="imageUrls")
    stock_quantity: int = Field(alias="stockQuantity")
    attributes: list[ProductAttribute]
    suitable_for: list[str] = Field(alias="suitableFor")
    not_suitable_for: list[str] = Field(alias="notSuitableFor")
    description: str


class ProductUpsertInput(DomainModel):
    product_id: str | None = Field(default=None)
    merchant_id: str
    name: str
    brand: str
    category_id: str
    image_url: str
    price: str
    market_price: str
    stock_quantity: int
    stock_status: str
    tags: list[str]
    selling_points: list[str]
    recommend_reason: str
    risk_notes: list[str]
    description: str


class ProductSKU(DomainModel):
    sku_id: str = Field(alias="skuId")
    product_id: str = Field(alias="productId")
    sku_name: str = Field(alias="skuName")
    price: str
    stock_quantity: int = Field(alias="stockQuantity")
    stock_status: str = Field(alias="stockStatus")
    specs: dict[str, str]


class ProductReview(DomainModel):
    review_id: str
    order_id: str
    order_item_id: str
    product_id: str
    sku_id: str | None = Field(default=None)
    account_id: str
    username: str | None = Field(default=None)
    rating: int
    content: str
    tags: list[str]
    status: str
    merchant_reply: str | None = Field(default=None)
    merchant_replied_at: datetime | None = Field(default=None)
    created_at: datetime
    updated_at: datetime


class ProductReviewInput(DomainModel):
    rating: int
    content: str
    tags: list[str]
