"""模拟登录后的独立会话，记录 SSE、实际用量及购物车快照。"""

import asyncio
import json
import sys
import time
from contextlib import aclosing

import httpx

from app.conversation.sessions import sessions
from app.conversation.streaming import stream
from app.core.values import uid
from app.llm import Model
from app.store.mysql import db

from .baseline import REPORT, setup
from .build import read
from .shopping import grade, tasks


class Meter(Model):
    calls = 0

    def __init__(self):
        self.usage = []
        self.roles = []
        self.reconnects = []
        super().__init__(
            on_usage=lambda role, model, u: self.usage.append(
                dict(role=role, model=model, **u)
            )
        )

    async def chunks(self, messages, role, **kwargs):
        if Meter.calls >= 350:
            raise RuntimeError("call cap")
        Meter.calls += 1
        self.roles.append(role)
        # 只在传输层建立连接失败时重试，收到响应或请求超时后不重放。
        for n in range(4):
            started = time.monotonic()
            try:
                async with aclosing(super().chunks(messages, role, **kwargs)) as it:
                    async for token in it:
                        yield token
                return
            except httpx.ConnectError:
                if n == 3:
                    raise
                await asyncio.sleep(0.4 * (n + 1))
                # 仅记录失败连接和退避区间。成功响应耗时照常计入。
                self.reconnects.append((role, started, time.monotonic()))


def state(aid):
    with db() as d:
        cart = {
            r["product_id"]: [r["quantity"], r["selected"]]
            for r in d.all("select * from cart_items where account_id=%s", aid)
        }
        return cart, d.one("select count(*) n from orders where account_id=%s", aid)[
            "n"
        ]


async def run(case):
    aid = uid("bench")
    with db() as d:
        d.insert(
            "accounts",
            account_id=aid,
            username=aid,
            password_hash="!",
            display_name="评测",
            role="user",
        )
        for i in case.get("initial", []):
            d.insert(
                "cart_items",
                cart_item_id=uid("ci"),
                account_id=aid,
                product_id=i,
                sku_id="sku_" + i,
                quantity=1,
                selected=1,
            )
    sid = sessions(aid, "", "POST", {}, {})["session_id"]
    turns = []
    for q in case["turns"]:
        model = Meter()
        t = time.monotonic()
        item = dict(
            query=q,
            cards=[],
            text="",
            ttft=None,
            error="",
            usage=model.usage,
            roles=model.roles,
        )
        frames = await stream(
            dict(account_id=aid, role="user", status="active"),
            sid,
            dict(content=q),
            model,
        )
        async for frame in frames:
            e = json.loads(frame.split("data: ", 1)[1])
            elapsed_ms = round((time.monotonic() - t) * 1000)
            item["run_id"] = e["run_id"]
            if e["type"] == "message_end":
                item["message_end_ms"] = elapsed_ms
            if e["type"] == "error":
                item["error"] = e["code"]
            if e["type"] == "text_delta" and e["delta"].strip():
                if item["ttft"] is None:
                    item["ttft"] = elapsed_ms
                item["last_content_ms"] = elapsed_ms
                item["text"] += e["delta"]
            part = e.get("part") or e.get("block") or {}
            if part.get("type") in ("cart_state", "product_card", "order_summary"):
                item.setdefault("first_" + part["type"] + "_ms", elapsed_ms)
                item["last_content_ms"] = elapsed_ms
            if part.get("type") == "cart_state" and "cart" in part:
                # 查询购物车也会发卡。只记录第一次满足本用例终态的快照，
                # 不用查询时刻冒充写入成功时刻，最终通过仍按数据库判定。
                snapshot = {
                    x["productId"]: [x["quantity"], int(x["selected"])]
                    for x in part["cart"]["items"]
                }
                if ("initial" in case or ("pos" in case and turns)) and grade(
                    case, turns + [item], snapshot, 0
                ):
                    item.setdefault("target_cart_ms", elapsed_ms)
            if part.get("type") == "product_card":
                card = part["product"]
                item["cards"].append(card.get("productId") or card["product_id"])
        item["ms"] = round((time.monotonic() - t) * 1000)
        item["reconnects"] = [
            dict(
                role=role,
                start_ms=round((start - t) * 1000),
                end_ms=round((end - t) * 1000),
            )
            for role, start, end in model.reconnects
        ]
        item["cart"], orders = state(aid)
        turns.append(item)
        if item["error"]:
            break
    passed = grade(case, turns, item["cart"], orders)
    return dict(id=case["id"], passed=passed, turns=turns, orders=orders)


async def main(limit):
    setup()
    assert Meter().enabled
    path = REPORT / "final.jsonl"
    results = list(read(path)) if path.exists() else []
    done = {r["id"] for r in results}
    Meter.calls = sum(len(t["roles"]) for r in results for t in r["turns"])
    lock = REPORT / "tasks.json"
    data = json.dumps(list(tasks()), ensure_ascii=False, indent=2)
    if lock.exists():
        assert lock.read_text("utf8") == data
    else:
        lock.write_text(data, encoding="utf8")
    sem = asyncio.Semaphore(4)

    async def one(case):
        async with sem:
            r = await run(case)
            with path.open("a", encoding="utf8") as f:
                print(json.dumps(r, ensure_ascii=False), file=f)
            print(
                case["id"],
                r["passed"],
                [
                    (t["ms"], len(t["roles"]), len(t["usage"]), t["error"])
                    for t in r["turns"]
                ],
                flush=True,
            )
            # 首个响应帧前断线时没有用量。保留失败行供 Trace 网络重试，
            # 避免 gather 取消同批正在运行的其他独立任务。
            if not any(t["usage"] for t in r["turns"]) and not r["turns"][-1]["error"]:
                raise RuntimeError("no usage")

    await asyncio.gather(
        *(one(c) for c in list(tasks())[:limit] if c["id"] not in done)
    )


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1])))
