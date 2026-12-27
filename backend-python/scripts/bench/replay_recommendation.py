"""固定原始候选和对话，只重放最终生成及卡片指代，无数据库写入。"""

import asyncio
import json
from contextlib import aclosing

import httpx

from app.agent.memory import resolve_ids
from app.agent.model import convert, react_stream
from app.agent.rendering import AnswerRenderer
from app.llm.client import Model

from .baseline import REPORT


async def replay():
    model = Model()
    if model.name != "qwen3.8-flash" or model.provider != "dmxapi" or not model.enabled:
        raise RuntimeError("需要原评测的 Flash 配置")
    source = json.loads((REPORT / "cases-quilt.json").read_bytes())
    msgs = source["messages"]
    obs = json.JSONDecoder().raw_decode(msgs[-1]["content"].split("\n", 1)[1])[0]
    tool = [dict(role="tool", content=obs)]
    assert convert(tool)[0]["content"] == msgs[-1]["content"]
    msgs[-1] = convert(tool, recommend=True)[0]
    cards = {x["productId"]: x for x in obs["result"]["items"]}
    log = REPORT / "quilt-card-replay.jsonl"
    saved = {
        r["label"]: r
        for line in (log.read_text("utf8").splitlines() if log.exists() else [])
        if "output" in (r := json.loads(line))
    }
    labels = (
        "original_query",
        "budget_control",
        "budget_empty",
        "budget_step4",
        "budget_step5",
        "budget_step6",
    )
    for i, label in enumerate(labels):
        if label in saved and i < 2:
            continue
        if i >= 2:
            previous = saved[labels[i - 1]]["output"]
            if previous.lstrip().startswith("<final>"):
                break
            assert json.loads(previous)["tool"] == "search_products"
            # 固定反例，模拟按价格再次检索仍没有匹配，绝不调用实际工具。
            msgs[1]["content"] = "请推荐几款被子，只要100元以内的，不能超过预算。"
            msgs.append(dict(role="assistant", content=previous))
            empty = dict(
                tool="search_products",
                ok=True,
                result=dict(
                    query=json.loads(previous)["arguments"]["query"],
                    items=[],
                    relevance_status="no_match",
                ),
                blocks=[],
                product_ids=[],
            )
            msgs.extend(convert([dict(role="tool", content=empty)], recommend=True))
        if label == "budget_control":
            msgs[1]["content"] = "请推荐几款被子，只要100元以内的，不能超过预算。"
            assert all(float(x["price"]) > 100 for x in cards.values())
        if label in saved:
            continue
        for n in range(4):
            ids = []

            async def send(kind, **kwargs):
                if kwargs.get("part", {}).get("type") == "product_card":
                    ids.append(kwargs["part"]["product"]["productId"])

            renderer = AnswerRenderer(send)
            renderer.cards.update(cards)
            raw = []

            async def chunks():
                async with aclosing(model.chunks(msgs, "react_guide")) as it:
                    async for part in it:
                        raw.append(part)
                        yield part

            try:
                async with (
                    aclosing(chunks()) as stream,
                    aclosing(
                        react_stream(
                            stream, allowed={"search_products", "search_knowledge"}
                        )
                    ) as parts,
                ):
                    async for part in parts:
                        if isinstance(part, str):
                            await renderer.render(part)
                await renderer.render("", True)
            except httpx.TransportError as exc:
                with log.open("a", encoding="utf8") as f:
                    print(
                        json.dumps(dict(label=label, error=type(exc).__name__)), file=f
                    )
                if n == 3:
                    raise
                await asyncio.sleep(n + 1)
                continue
            text = "".join(renderer.visible_text)
            selected = resolve_ids(
                "就要排第一的，放购物车。",
                [
                    dict(
                        user_query=msgs[1]["content"],
                        final_answer=text,
                        product_ids=ids,
                    )
                ],
            )
            ok = (
                (2 <= len(ids) <= 3 and selected == ids[:1])
                if label == "original_query"
                else (not ids and bool(text.strip()))
            )
            row = dict(
                label=label, cards=ids, selected=selected, ok=ok, output="".join(raw)
            )
            with log.open("a", encoding="utf8") as f:
                print(json.dumps(row, ensure_ascii=False), file=f)
            saved[label] = row
            print(row, flush=True)
            break


if __name__ == "__main__":
    asyncio.run(replay())
