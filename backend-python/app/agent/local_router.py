"""实验用本地路由。只决定意图，永远不生成工具参数或绕过交易授权。"""

import asyncio
import json
import math
import re
from functools import lru_cache
from operator import mul
from time import monotonic

import httpx

from app.agent.prompts.routing import GUIDE, SERVICES
from app.core.settings import ROOT
from app.core.telemetry import elapsed, record
from app.rag import vectors

ARTIFACT = ROOT / "backend-python/.local/bench/local-router-v1/router.json"
SENSITIVE = re.compile(
    "结算|结账|下单|支付|付款|订单|收货|撤单|退款|领券|售后|发票|投诉|地址|密码"
)
CONTEXT = re.compile(
    "相关会话记忆|上传图片|刚才|上一个|那个|那款|第[一二三四五六七八九十0-9]|上一轮"
)


@lru_cache(maxsize=1)
def load_router():
    data = json.loads(ARTIFACT.read_bytes())
    if (
        data["model"] != "BAAI/bge-m3"
        or data["kind"] != "knn"
        or sorted(data["labels"]) != sorted(set(GUIDE) | SERVICES)
        or len(data["samples"]) != len(data["targets"])
        or len(data["samples"]) < 5
        or any(
            len(v) != 1024 or not math.isclose(math.hypot(*v), 1, abs_tol=0.001)
            for v in data["samples"]
        )
        or any(not 0 <= i < len(data["labels"]) for i in data["targets"])
        or not 0 < data["temperature"] <= 10
        or not 0.5 <= data["threshold"] <= 1
        or not 0.1 <= data["margin"] <= 1
    ):
        raise ValueError("invalid local router")
    return data


def predict(data, vector):
    """与离线训练一致，余弦距离倒数加权投票，加平滑后按温度校准。"""
    if len(vector) != 1024 or not math.isclose(math.hypot(*vector), 1, abs_tol=0.001):
        raise ValueError("invalid BGE vector")
    sims = [sum(map(mul, vector, sample)) for sample in data["samples"]]
    votes = [0.1] * len(data["labels"])
    for i in sorted(range(len(sims)), key=sims.__getitem__, reverse=True)[:5]:
        votes[data["targets"][i]] += 1 / max(1e-6, 1 - sims[i])
    weights = [v ** (1 / data["temperature"]) for v in votes]
    a, b = sorted(range(len(weights)), key=weights.__getitem__, reverse=True)[:2]
    return (
        data["labels"][a],
        weights[a] / sum(weights),
        (weights[a] - weights[b]) / sum(weights),
    )


def decision(data, query, vector):
    intent, confidence, margin = predict(data, vector)
    reason = "accepted"
    if confidence < data["threshold"] or margin < data["margin"]:
        reason = "low_confidence"
    elif intent == "cart_service":
        if not re.search("购物车|加购", query) or re.search(
            "不要|别|先不|不想|不买|吗|怎么|如何|[?？]", query
        ):
            reason = "ambiguous_cart"
    elif intent not in GUIDE or re.search("购物车|加购|订单|删除|移除", query):
        reason = "service_or_mixed"
    return dict(intent=intent, confidence=confidence, margin=margin, reason=reason)


async def local_intent(query, policy):
    start = monotonic()
    if SENSITIVE.search(query) or CONTEXT.search(query) or len(query) > 100:
        info = {"reason": "sensitive_or_context"}
    else:
        try:
            # 给本地编码设总等待上限，GPU 忙或缺少权重时沿用原路由。
            def infer():
                data = load_router()
                return decision(data, query, vectors.embed(query))

            info = await asyncio.wait_for(asyncio.to_thread(infer), timeout=0.5)
            if info["intent"] not in policy:
                info["reason"] = "disabled"
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            ArithmeticError,
            httpx.HTTPError,
            asyncio.TimeoutError,
        ):
            info = {"reason": "local_unavailable"}
    ok = info["reason"] == "accepted"
    await record(
        "planner.local", "accepted" if ok else "fallback", info, elapsed(start)
    )
    return info.get("intent") if ok else None
