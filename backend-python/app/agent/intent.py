"""识别导购与非导购请求，再根据细分意图选择工具策略。"""

import json
import os
import re
from typing import Literal

from pydantic import BaseModel, Field

from app.agent.prompts.routing import GUIDE, SERVICES, SINGLE_INTENT
from app.core.telemetry import record


class RouteDecision(BaseModel):
    route: Literal["guide", "non_guide"]


class IntentDecision(BaseModel):
    intent: str = Field(min_length=1)
    level: str | int | None = ""
    secondary_level: str | int | None = ""


async def _single_pass(model, p, q, policy):
    """只接受已配置的具体意图。格式错误或无法判断时回到原两级路由。"""
    try:
        data = await model.structured(
            p.get("single_intent", SINGLE_INTENT), q, "planner_single"
        )
        intent = IntentDecision.model_validate(data).intent
        if intent not in policy or (intent not in GUIDE and intent not in SERVICES):
            raise ValueError("unknown intent")
    except ValueError:
        await record("planner", "fallback", {"reason": "invalid_single_intent"})
        return None
    return _plan(intent, q)


def _plan(intent, q):
    level, secondary = GUIDE.get(intent, ("", ""))
    return dict(
        query=q,
        route="guide" if intent in GUIDE else "non_guide",
        intent=intent,
        level=level,
        secondary_level=secondary,
    )


async def case_plan(model, prompts, query, history, files):
    """案例模式先判断任务边界，再由原记忆模块在限定的历史内解析商品。"""
    if os.getenv("SHOP_ROUTING") != "cases" or not model.enabled or files:
        return None
    from app.agent.case_router.planner import decide

    result = await decide(
        model, json.loads(prompts["intent_tool_policy"]), query, history
    )
    if not result:
        return None
    decision, answer = result
    return dict(
        _plan(decision.intent, query),
        keep=decision.keep,
        slots=decision.slots.model_dump(exclude_none=True),
        direct_answer=answer,
    )


async def classify(model, p, q, *, has_context=False):
    """返回问题、路由、细分意图及层级信息。

    启用模型时先确定路由，再用对应提示词分类。模型返回的意图必须存在于策略表中。
    未启用模型时按规则顺序取首个匹配项，规则顺序会影响包含多个意图的问题。
    """
    policy = json.loads(p["intent_tool_policy"])
    if model.enabled:
        if os.getenv("SHOP_ROUTING") == "hybrid" and not has_context:
            from app.agent.local_router import local_intent

            intent = await local_intent(q, policy)
            if intent:
                return _plan(intent, q)
        # 涉及订单、支付及结算时保留原路径，分类结果不替代写操作授权。
        if os.getenv("SHOP_ROUTING") == "single" and not re.search(
            "结算|结账|下单|支付|付款|订单|收货|撤单|退款", q
        ):
            plan = await _single_pass(model, p, q, policy)
            if plan:
                return plan
        route = RouteDecision.model_validate(
            await model.structured(p["route"], q, "planner_route")
        ).route
        key = route + "_intent"
        pred = IntentDecision.model_validate(
            await model.structured(p[key], q, "planner_" + key)
        ).model_dump()
        intent = pred["intent"]
        if intent not in policy:
            raise ValueError("invalid intent")
    else:
        rules = [
            ("navigation_service", "打开|跳转"),
            ("cart_service", "购物车|加购|放车里|车里|加到|加进"),
            ("order_service", "订单|下单|结算|物流"),
            ("coupon_service", "优惠|满减"),
            ("after_sales_service", "售后|退款|换货|发票"),
            ("review_service", "评价|差评"),
            ("account_service", "地址|手机号"),
            ("chitchat", "你好|谢谢|晚安"),
            ("compare_decide", "比较|对比|哪个好|区别"),
            ("outfit_styling", "穿搭|怎么搭"),
            ("category_shop_complex", "预算|以内"),
        ]
        intent = next(
            (i for i, r in rules if re.search(r, q)), "category_shop_no_brand"
        )
        route = (
            "non_guide"
            if intent.endswith("_service") or intent == "chitchat"
            else "guide"
        )
        pred = {}
    return dict(
        query=q,
        route=route,
        intent=intent,
        level=pred.get("level", ""),
        secondary_level=pred.get("secondary_level", ""),
    )
