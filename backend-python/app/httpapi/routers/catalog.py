from fastapi import APIRouter

from app import commerce as biz
from app.core.errors import fail
from app.core.values import page
from app.domain import Merchant, ProductCard
from app.httpapi.dependencies import Context
from app.httpapi.schemas import Page
from app.store import catalog
from app.store.catalog import categories, products
from app.store.mysql import db

router = APIRouter(tags=["catalog"])


@router.get("/categories/tree")
def category_tree(ctx: Context):
    with db() as d:
        return dict(items=categories(d))


@router.get(
    "/merchants", response_model=Page[Merchant], response_model_exclude_none=True
)
def merchants(ctx: Context):
    with db() as d:
        return page(
            catalog.active_merchants(d),
            ctx.query,
        )


@router.get(
    "/products", response_model=Page[ProductCard], response_model_exclude_none=True
)
def list_products(ctx: Context):
    with db() as d:
        return page(
            products(
                d,
                category=ctx.query.get("category_id"),
                keyword=ctx.query.get("keyword", ""),
            ),
            ctx.query,
        )


@router.get("/products/{rest:path}")
def product(ctx: Context):
    with db() as d:
        _, pid, *act = ctx.path.split("/")
        if act == ["skus"]:
            return page(
                catalog.skus(d, pid),
                ctx.query,
            )
        if act == ["reviews"]:
            return page(biz.reviews(d, pid), ctx.query)
        if not act:
            return products(d, pid)
        fail("not_found", "接口不存在", 404)


@router.get("/promotions")
def promotions(ctx: Context):
    with db() as d:
        return page(
            catalog.promotion_rules(d),
            ctx.query,
        )
