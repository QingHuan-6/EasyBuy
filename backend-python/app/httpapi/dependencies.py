import asyncio
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Annotated

from fastapi import (
    Depends,
    Request,
)

from app.accounts import service as account
from app.core.errors import fail

limits = defaultdict(deque)


def check_rate(key, limit):
    now = time.monotonic()
    bucket = limits[key]
    while bucket and bucket[0] < now - 60:
        bucket.popleft()
    if len(bucket) >= limit:
        fail("rate_limited", "请求过于频繁", 429)
    bucket.append(now)


def role(path):
    first = path.split("/")[0]
    if first in ["agent", "cart", "coupons", "orders", "orders:checkout", "speech"]:
        return "user"
    if first in ("eval", "admin"):
        return "admin"
    if first == "merchant":
        return "merchant"
    return None


def bearer(req):
    return req.headers.get("authorization", "").removeprefix("Bearer ").strip()


@dataclass(frozen=True)
class RequestContext:
    path: str
    method: str
    account: dict
    token: str
    body: dict
    query: dict
    size: int

    @property
    def key(self) -> str:
        return self.path.split("/", 2)[2] if self.path.count("/") > 1 else ""

    @property
    def account_id(self):
        return self.account.get("account_id")


async def context(request: Request):
    path = request.url.path.removeprefix("/api/v1/")
    method = request.method
    token = bearer(request)
    anon = path in [
        "auth/login",
        "speech/tts/config",
        "coupons/available",
        "auth/register",
        "merchants",
        "products",
        "categories/tree",
        "promotions",
    ] or path.startswith("products/")
    a = {} if anon else await asyncio.to_thread(account.authenticate, token, role(path))
    if path in ("auth/login", "auth/register"):
        check_rate(request.client.host + path, 120)
    if path in ("files", "uploads/avatar"):
        return RequestContext(path, method, a, token, {}, dict(request.query_params), 0)
    buf = await request.body()
    b = await request.json() if buf else {}
    if not isinstance(b, dict):
        fail()
    return RequestContext(
        path, method, a, token, b, dict(request.query_params), len(buf)
    )


Context = Annotated[RequestContext, Depends(context)]
