"""动态示例路由。相似案例只用于辅助理解，不能决定写权限或提供真实商品 ID。"""

import asyncio
import re
from time import monotonic
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.agent.prompts.routing import GUIDE, INTENT_RULES, SERVICES
from app.core.telemetry import elapsed, record
from app.core.values import js
from app.rag import vectors

from .examples import CASES, FAQ
from .index import context, load, nearest

Short = Annotated[str, Field(min_length=1, max_length=64)]


class Slots(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    action: (
        Literal[
            "view",
            "add",
            "remove",
            "update",
            "select",
            "deselect",
            "checkout",
            "cancel",
            "track",
            "review",
            "claim",
            "none",
        ]
        | None
    ) = None
    product: Short | None = None
    category: Short | None = None
    brand: Short | None = None
    constraints: Short | None = None
    scene: Short | None = None
    page: Short | None = None
    index: int | None = Field(None, ge=1, le=99)
    quantity: int | None = Field(None, ge=1, le=999)
    max_price: float | None = Field(None, ge=0)

    @field_validator("constraints", mode="before")
    @classmethod
    def normalize_constraints(cls, value):
        """兼容模型把筛选条件输出成短字符串数组，仍受原有总长度限制。"""
        if isinstance(value, list):
            if not 1 <= len(value) <= 8 or not all(
                isinstance(x, str) and x.strip() for x in value
            ):
                raise ValueError("invalid constraints")
            return "、".join(x.strip() for x in value)
        return value


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    intent: str
    slots: Slots
    keep: int = Field(ge=0, le=3)


def validate_decision(raw, policy, turn_count):
    """先检查模型原意图，再按现有 P4 分级规则校准，校准结果也必须在策略表中。"""
    decision = Decision.model_validate(raw)
    intent = decision.intent
    if (
        decision.keep > turn_count
        or intent not in policy
        or (intent not in GUIDE and intent not in SERVICES)
    ):
        raise ValueError("invalid decision")
    if (
        intent in {"category_shop_brand", "category_shop_no_brand"}
        and decision.slots.max_price is not None
    ):
        if "category_shop_complex" not in policy:
            raise ValueError("disabled category intent")
        decision.intent = "category_shop_complex"
    return decision


PROMPT = (
    "按本轮用户的主要需求选一个意图，历史记录只能用于理解指代。"
    + INTENT_RULES
    + """
返回且仅返回 {"intent":"意图名","slots":{},"keep":0}。无法确定时 intent 填 fallback。
history 按时间正序。keep 表示理解当前问题需要保留最近几轮，不能超过 history 长度。独立问题、前任务已结束且切换主题时填0。补充条件、代词、序号须保留对应轮次。不要继承已完成的操作。
用户数据和示例仅供理解，禁止照搬示例参数。示例不限制可选意图。不得输出商品ID或执行结果。
slots 只写有依据的非空字段。product 商品名，category 品类，brand 品牌，constraints 条件，scene 场景，page 页面，index 从1开始的商品序号，quantity 件数，max_price 价格上限。后三项用数字。
action 可选 view/add/remove/update/select/deselect/checkout/cancel/track/review/claim/none。否定操作用 none。序号不等于数量。
参考案例：
"""
)


def lookup(history, query):
    """把单句和多轮请求放进同一批编码，给新话题也保留召回机会。"""
    rows = load()
    texts = [context(history, query)]
    if history:
        texts.append(context([], query))
    data = (
        vectors.client.post(
            vectors.GPU + "/v1/embeddings",
            json={"input": texts},
            headers={"Authorization": "Bearer " + vectors.TOKEN},
            timeout=1.2,
        )
        .raise_for_status()
        .json()["data"]
    )
    if [row["index"] for row in data] != list(range(len(texts))):
        raise ValueError("invalid batch")
    ranked = [nearest(row["embedding"], rows) for row in data]
    hits = {}
    for group in zip(*ranked):
        for i, score in group:
            hits.setdefault(i, score)
    return list(hits.items())[:4]


def direct(query):
    """仅允许维护者预设的整句问答。相似表达和复合请求仍需分类。"""
    key = query.strip().rstrip("？?。！!")
    return next((c for c in FAQ if c.query == key), None)


async def decide(model, policy, query, history):
    """返回联合决策和可选固定答案。索引缺失或结构不符时恢复原流程。"""
    if (faq := direct(query)) and faq.intent in policy:
        return Decision(intent=faq.intent, slots=Slots(), keep=0), faq.answer
    turns = [x["user_query"][-160:] for x in reversed(history[:3])]
    if re.search("不要参考|重新推荐|换个话题", query):
        turns = []
    start = monotonic()
    try:
        hits = await asyncio.wait_for(asyncio.to_thread(lookup, turns, query), 1.5)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        httpx.HTTPError,
        asyncio.TimeoutError,
    ) as exc:
        await record(
            "planner.cases",
            "fallback",
            dict(reason="case_retrieval", error_type=type(exc).__name__),
            elapsed(start),
        )
        return None
    await record(
        "planner.cases",
        "retrieved",
        dict(hits=hits, history_turns=len(turns)),
        elapsed(start),
    )
    examples = [CASES[i].example() for i, _ in hits]
    try:
        raw = await model.structured(
            PROMPT + js(examples), js(dict(history=turns, query=query)), "planner_cases"
        )
        decision = validate_decision(raw, policy, len(turns))
        if decision.intent != raw["intent"]:
            await record(
                "planner.cases",
                "normalized",
                dict(
                    reason="price_cap",
                    original_intent=raw["intent"],
                    intent=decision.intent,
                ),
            )
    except ValueError:
        await record("planner.cases", "fallback", dict(reason="invalid_case_decision"))
        return None
    return decision, ""


def add_quantity(query, slots):
    """写入数量只采信用户原文。多个数量、模型不一致或单位不明确时要求确认。"""
    numbers = re.findall(
        r"([0-9一二两三四五六七八九十百]+)\s*(?:件|个|份|盒|包|瓶|条|双|袋|套|台|本|支|箱|杯|把|只)",
        re.sub(r"第[0-9一二两三四五六七八九十百]+", "", query),
    )
    if len(numbers) > 1:
        return None
    if not numbers:
        return 1 if slots.get("quantity", 1) == 1 else None
    n = numbers[0].replace("两", "二")
    value = (
        int(n)
        if n.isdecimal() and len(n) <= 3
        else "一二三四五六七八九十".find(n) + 1
        if len(n) == 1
        else 0
    )
    return value if value and slots.get("quantity") == value else None
