"""HTTP request contracts. Keep the Go server's tolerance for extension fields."""

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, StrictBool

from app.domain import Account


class Payload(BaseModel):
    model_config = ConfigDict(extra="allow")

    def data(self):
        return self.model_dump(exclude_unset=True, exclude_none=True)


class Credentials(Payload):
    username: str
    password: str
    display_name: str | None = None


class SignedIn(BaseModel):
    token: str
    account: Account


T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    page: int
    page_size: int
    total: int


class AddItem(Payload):
    product_id: str = ""
    sku_id: str | None = None
    quantity: int = 1


class UpdateItem(Payload):
    selected: StrictBool | None = None
    quantity: int | None = None


class Message(Payload):
    content: str = ""
    client_message_id: str | None = None
    attachments: list[dict] | None = None


class Query(Payload):
    query: str = ""


class KnowledgeQuery(Query):
    keyword: str | None = None
    top_k: int = 5


class ProductQuery(Query):
    limit: int | None = None
    constraints: dict | None = None
    negative: dict | None = None
    llm_filter_enabled: bool | None = None


class ImageQuery(Payload):
    file_id: str | None = None
    object_key: str | None = None
    image_url: str | None = None
    top_k: int | None = None


class OrderAction(Payload):
    method: str | None = None
    reason: str | None = None


class Review(Payload):
    rating: int = 0
    content: str = ""
    tags: list[str] | None = None
