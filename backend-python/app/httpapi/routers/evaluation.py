import asyncio

from fastapi import APIRouter

from app.agent.intent import classify
from app.agent.prompts import prompt_map
from app.core.errors import require
from app.httpapi.dependencies import Context
from app.httpapi.schemas import ImageQuery, KnowledgeQuery, ProductQuery, Query
from app.imagevector.search import image
from app.llm import Model
from app.rag.knowledge import knowledge
from app.rag.products import evaluate_products

router = APIRouter(tags=["evaluation"])


@router.post("/eval/intent")
async def intent(ctx: Context, body: Query):
    prompts = await asyncio.to_thread(prompt_map)
    return await classify(
        Model(),
        prompts,
        require(body.query.strip(), "empty_query", "请输入问题", 400),
    )


@router.post("/eval/rag")
def documents(ctx: Context, body: KnowledgeQuery):
    return knowledge(body.data())


@router.post("/eval/products")
def product_search(ctx: Context, body: ProductQuery):
    return evaluate_products(body.data())


@router.post("/search/image")
@router.post("/eval/image-search")
def image_search(ctx: Context, body: ImageQuery):
    return image(ctx.account, body.data())
