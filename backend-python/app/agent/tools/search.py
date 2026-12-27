"""将商品、知识和图片检索适配为工具调用。"""

from pydantic import BaseModel, Field

from app.imagevector.search import image
from app.rag.knowledge import knowledge
from app.rag.products import search

from .base import Definition, Identifier, Limited


class Filters(BaseModel):
    brands: list[str] | None = None
    categories: list[str] | None = None
    terms: list[str] | None = None


class SearchProducts(Limited):
    query: Identifier
    constraints: Filters | None = None
    negative: Filters | None = None


class SearchKnowledge(Limited):
    query: Identifier
    limit: int = Field(default=3, ge=1, le=20)


class SearchImage(Limited):
    file_id: str | None = None
    image_url: str | None = None
    object_key: str | None = None


def by_image(account, files, args):
    """优先采用本轮第一个附件作为图片来源，并将工具参数 limit 转成图片检索的 top_k。"""
    if files:
        f = files[0]
        args = dict(
            file_id=f.get("file_id") or f.get("attachment_id"),
            image_url=f.get("url"),
            object_key=f.get("object_key"),
            limit=args["limit"],
        )
    return image(account, dict(args, top_k=args["limit"]))


TOOLS = {
    "search_products": Definition(
        SearchProducts, lambda account, files, args: search(args), False
    ),
    "search_knowledge": Definition(
        SearchKnowledge,
        lambda account, files, args: knowledge(
            dict(query=args["query"], top_k=args["limit"])
        ),
        False,
    ),
    "search_image_products": Definition(SearchImage, by_image, False),
}
