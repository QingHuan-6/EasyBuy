from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.backoffice import management
from app.backoffice.dashboard import dashboard
from app.backoffice.products import product
from app.backoffice.prompts import prompts
from app.configcenter import configuration
from app.core.errors import fail
from app.httpapi.dependencies import Context
from app.rag import indexing
from app.rag.vectors import status
from app.store.mysql import db

router = APIRouter(tags=["management"])


def merchant_id(ctx: Context):
    mid = ctx.account.get("merchant_id")
    if not mid:
        fail("forbidden", "账号没有关联商家", 403)
    return mid


@router.get("/admin/accounts")
@router.patch("/admin/accounts/{rest:path}")
def admin_accounts(ctx: Context):
    mid = None
    with db() as d:
        result = management.resources(
            d, "accounts", mid, ctx.key, ctx.method, ctx.body, ctx.query
        )
    return result


@router.get("/admin/agent/runs")
@router.get("/admin/agent/runs/{rest:path}")
def admin_agent(ctx: Context):
    with db() as d:
        result = management.runs(d, ctx.key, ctx.query)
    return result


@router.get("/admin/configs")
@router.patch("/admin/configs/{rest:path}")
def admin_configs(ctx: Context):
    return configuration.configs(ctx.key, ctx.body, ctx.query)


@router.get("/admin/documents")
def admin_documents(ctx: Context):
    mid = None
    with db() as d:
        result = management.documents(
            d, mid, ctx.method, ctx.body, ctx.query, parse=False
        )
    if ctx.method != "GET":
        indexing.dirty.set()
    return result


@router.get("/admin/evals")
@router.get("/admin/evals/reports/{rest:path}")
def admin_evals(ctx: Context):
    return dashboard(ctx.key)


@router.get("/admin/merchants")
@router.patch("/admin/merchants/{rest:path}")
def admin_merchants(ctx: Context):
    mid = None
    with db() as d:
        result = management.resources(
            d, "merchants", mid, ctx.key, ctx.method, ctx.body, ctx.query
        )
    if ctx.method != "GET":
        indexing.dirty.set()
    return result


@router.get("/admin/orders")
@router.patch("/admin/orders/{rest:path}")
def admin_orders(ctx: Context):
    mid = None
    with db() as d:
        result = management.orders(d, mid, ctx.key, ctx.method, ctx.body, ctx.query)
    return result


@router.get("/admin/products")
@router.patch("/admin/products/{rest:path}")
def admin_products(ctx: Context):
    mid = None
    with db() as d:
        result = management.resources(
            d, "products", mid, ctx.key, ctx.method, ctx.body, ctx.query
        )
    if ctx.method != "GET":
        indexing.dirty.set()
    return result


@router.get("/admin/promotions")
@router.post("/admin/promotions")
@router.patch("/admin/promotions/{rest:path}")
def admin_promotions(ctx: Context):
    mid = None
    with db() as d:
        if ctx.method == "POST":
            return management.create_promotion(d, mid, ctx.body)
        result = management.resources(
            d, "promotions", mid, ctx.key, ctx.method, ctx.body, ctx.query
        )
    return result


@router.get("/admin/prompts")
@router.patch("/admin/prompts/{rest:path}")
@router.post("/admin/prompts/{rest:path}")
def admin_prompts(ctx: Context):
    with db() as d:
        result = prompts(d, ctx.key, ctx.method, ctx.body, ctx.query, ctx.account_id)
    return result


@router.get("/admin/reviews")
@router.patch("/admin/reviews/{rest:path}")
def admin_reviews(ctx: Context):
    mid = None
    with db() as d:
        result = management.reviews(d, mid, ctx.key, ctx.method, ctx.body, ctx.query)
    return result


@router.post("/admin/unstructured-ingestions")
def admin_unstructured_ingestions(ctx: Context):
    mid = None
    with db() as d:
        result = management.documents(
            d, mid, ctx.method, ctx.body, ctx.query, parse=True
        )
    if ctx.method != "GET":
        indexing.dirty.set()
    return JSONResponse(result, status_code=201)


@router.get("/admin/vector/status")
def admin_vector(ctx: Context):
    return status()


@router.get("/merchant/documents")
@router.post("/merchant/documents")
def merchant_documents(ctx: Context):
    mid = merchant_id(ctx)
    with db() as d:
        result = management.documents(
            d, mid, ctx.method, ctx.body, ctx.query, parse=False
        )
    if ctx.method != "GET":
        indexing.dirty.set()
    return result


@router.get("/merchant/orders")
@router.patch("/merchant/orders/{rest:path}")
def merchant_orders(ctx: Context):
    mid = merchant_id(ctx)
    with db() as d:
        result = management.orders(d, mid, ctx.key, ctx.method, ctx.body, ctx.query)
    return result


@router.post("/merchant/products")
@router.patch("/merchant/products/{rest:path}")
@router.delete("/merchant/products/{rest:path}")
def merchant_products(ctx: Context):
    mid = merchant_id(ctx)
    with db() as d:
        result = product(d, ctx.method, mid, ctx.key, ctx.body)
    if ctx.method != "GET":
        indexing.dirty.set()
    return result


@router.get("/merchant/promotions")
@router.post("/merchant/promotions")
@router.patch("/merchant/promotions/{rest:path}")
def merchant_promotions(ctx: Context):
    mid = merchant_id(ctx)
    with db() as d:
        if ctx.method == "POST":
            return management.create_promotion(d, mid, ctx.body)
        result = management.resources(
            d, "promotions", mid, ctx.key, ctx.method, ctx.body, ctx.query
        )
    return result


@router.get("/merchant/reviews")
@router.post("/merchant/reviews/{rest:path}")
def merchant_reviews(ctx: Context):
    mid = merchant_id(ctx)
    with db() as d:
        result = management.reviews(d, mid, ctx.key, ctx.method, ctx.body, ctx.query)
    return result


@router.post("/merchant/unstructured-ingestions")
def merchant_unstructured_ingestions(ctx: Context):
    mid = merchant_id(ctx)
    with db() as d:
        result = management.documents(
            d, mid, ctx.method, ctx.body, ctx.query, parse=True
        )
    if ctx.method != "GET":
        indexing.dirty.set()
    return JSONResponse(result, status_code=201)
