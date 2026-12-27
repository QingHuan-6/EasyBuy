import asyncio
import json
import logging
import re

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.agent.prompts import prompt_map
from app.conversation import sessions, streaming
from app.core.errors import fail
from app.httpapi.dependencies import Context, check_rate
from app.httpapi.schemas import Message
from app.llm import Model
from app.store.mysql import db

router = APIRouter(tags=["conversation"])


@router.post("/agent/guide-suggestions")
async def suggestions(ctx: Context):
    data = {
        "cart": ["购物车里有什么", "算一下优惠", "帮我结算"],
        "orders": ["查一下物流", "最近买了什么", "怎么申请售后"],
        "products": ["推荐一款手机", "有哪些优惠", "帮我选跑鞋"],
        "product_detail": ["这款怎么样", "大家怎么评价", "有什么优惠"],
    }
    if ctx.body.get("page") not in data:
        fail()
    items = [
        dict(id=str(i), question=x, reason="页面建议")
        for i, x in enumerate(data[ctx.body["page"]])
    ]
    model = Model()
    if model.enabled:
        try:
            prompts = await asyncio.to_thread(prompt_map)
            r = await model.structured(
                prompts["guide_suggestions"],
                json.dumps(dict(**ctx.body, candidates=items), ensure_ascii=False),
                "guide_suggestions",
            )
            if r.get("items"):
                items = r["items"]
        except Exception:
            logging.warning("using default suggestions")
    return dict(items=items[: max(1, min(3, int(ctx.body.get("limit") or 3)))])


@router.get("/agent/sessions")
@router.get("/agent/sessions/search")
@router.post("/agent/sessions")
@router.get("/agent/sessions/{rest:path}")
@router.patch("/agent/sessions/{rest:path}")
@router.delete("/agent/sessions/{rest:path}")
def session(ctx: Context):
    return sessions.sessions(
        ctx.account_id,
        ctx.path[len("agent/sessions") :].lstrip("/"),
        ctx.method,
        ctx.body,
        ctx.query,
    )


@router.post("/agent/sessions/{rest:path}")
async def post_session(ctx: Context):
    if re.fullmatch(r"agent/sessions/[^/]+/messages:stream", ctx.path):
        check_rate(ctx.account_id, 120)
        events = await streaming.stream(
            ctx.account, ctx.path.split("/")[2], Message.model_validate(ctx.body).data()
        )
        return StreamingResponse(
            events,
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    return await asyncio.to_thread(session, ctx)


@router.get("/agent/runs/{rest:path}")
@router.post("/agent/runs/{rest:path}")
async def run(ctx: Context):
    if (
        ctx.method == "POST"
        and ctx.path.startswith("agent/runs/")
        and ctx.path.endswith(":cancel")
    ):
        rid = ctx.path.split("/")[-1][:-7]
        result = await asyncio.to_thread(
            sessions.cancel, ctx.account["account_id"], rid
        )
        if rid in streaming.active:
            streaming.active[rid].cancel()
        return result
    if ctx.method == "GET" and ctx.path.endswith("/trace"):
        return await asyncio.to_thread(
            load_trace, ctx.account_id, ctx.path.split("/")[2]
        )
    fail("not_found", "接口不存在", 404)


def load_trace(account_id, run_id):
    with db() as d:
        return sessions.trace_rows(d, account_id, run_id)
