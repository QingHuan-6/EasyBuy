"""用四条自编对话验证路由协议。prepare 只加载本地权重，run 只调用云端分类。"""

import argparse
import asyncio
import json
import os
from time import monotonic
from unittest.mock import patch

import httpx

from app.agent.case_router.index import INDEX, context

PROBES = [
    (
        ["帮我挑几款电饭煲"],
        "最多四百块",
        "category_shop_complex",
        1,
        {"max_price": 400},
    ),
    (
        ["推荐三种洗发水"],
        "第二个加入购物车，给我两瓶",
        "cart_service",
        1,
        {"action": "add", "index": 2, "quantity": 2},
    ),
    (
        ["把牙刷放进购物车"],
        "有卖收纳凳的吗",
        "category_shop_no_brand",
        0,
        {"category": "收纳凳"},
    ),
    (["购物车里有什么"], "别删除洗发水，我只想看看", "cart_service", 1, {}),
]
CACHE = INDEX.with_name("probe-v1.json")
LOG = INDEX.with_name("probe-results.jsonl")


def prepare():
    from scripts.build_case_index import offline

    texts = [context(h, q) for h, q, *_ in PROBES] + [q for _, q, *_ in PROBES]
    CACHE.write_text(json.dumps(dict(zip(texts, offline()(texts)))), "utf8")


async def run():
    from app.agent.case_router import planner as case_router
    from app.agent.intent import case_plan
    from app.core.settings import defaults
    from app.llm.client import Model

    prompts = {
        k.removeprefix("agent.prompt."): v["content"]
        for k, v in defaults["prompts"].items()
    }
    model = Model()
    if model.provider != "dmxapi" or model.name != "qwen3.8-flash" or not model.enabled:
        raise RuntimeError("requires configured DMX Flash")
    if os.getenv("SHOP_ROUTING") != "cases":
        raise RuntimeError("requires SHOP_ROUTING=cases")
    case_router.load()
    data = json.loads(CACHE.read_bytes())

    def post(url, *, json, **kwargs):
        assert url.endswith("/v1/embeddings")
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "data": [
                    {"index": i, "embedding": data[t]}
                    for i, t in enumerate(json["input"])
                ]
            },
        )

    old = (
        [json.loads(line) for line in LOG.read_text("utf8").splitlines()]
        if LOG.exists()
        else []
    )
    for num, (h, q, intent, keep, slots) in enumerate(PROBES, 1):
        previous = [r for r in old if r["id"] == num]
        row = previous[-1] if previous else {}
        if previous and not previous[-1].get("error"):
            continue
        for attempt in range(len(previous), len(previous) + 3):
            row = dict(id=num, attempt=attempt + 1)
            start = monotonic()
            try:
                with patch.object(case_router.vectors.client, "post", post):
                    plan = await case_plan(
                        model, prompts, q, [dict(user_query=t) for t in reversed(h)], []
                    )
                row["plan"] = plan
                row["ok"] = bool(
                    plan
                    and plan["intent"] == intent
                    and plan["keep"] == keep
                    and slots.items() <= plan["slots"].items()
                    and (
                        num != 4
                        or plan["slots"].get("action") in (None, "none", "view")
                    )
                )
            except httpx.TransportError as exc:
                row["error"] = type(exc).__name__
            row["ms"] = round((monotonic() - start) * 1000)
            with LOG.open("a", encoding="utf8") as f:
                print(json.dumps(row, ensure_ascii=False), file=f)
            print(row, flush=True)
            if "error" not in row:
                break
            await asyncio.sleep(1 + attempt)
        if row.get("error"):
            raise RuntimeError("network unavailable")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["prepare", "run"])
    if parser.parse_args().mode == "prepare":
        prepare()
    else:
        asyncio.run(run())
