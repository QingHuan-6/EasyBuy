"""只在专用测试库写入新合成账号。固定路由和生成分片，走真实 SSE、解析器、工具和事务。"""

import asyncio
import json
import os
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from app.agent import orchestrator
from app.agent.intent import _plan
from app.conversation.streaming import stream
from app.core.errors import ShopError
from app.core.values import js, uid
from app.store.mysql import db

ROOT = Path(__file__).resolve().parents[2] / ".local/bench/runs"
SALT = "d12bde84d66745599"
OTHER = "d40cda6362a1e4393"
OLD = "run_179757786348133580068c37c748a"
QUERY = "家里还有盐，购物车的食盐去掉吧。"


def archive(name):
    folder = ROOT / name

    def read(f):
        return [json.loads(s) for s in (folder / f).read_text("utf8").splitlines()]

    rows = read("final.jsonl")
    events = read("events.jsonl")
    turns = [t for r in rows for t in r["turns"]]
    ids = {t["run_id"] for t in turns}
    selected = [e for e in events if e["run"] in ids and e["stage"] == "tools"]
    salt = next(t for t in turns if t["query"] == QUERY)
    return dict(
        tasks=len(rows),
        passed=sum(r["passed"] for r in rows),
        turns=len(turns),
        writes=dict(
            Counter(
                e["event_type"]
                for e in selected
                if e["status"] == "ok" and e["event_type"].endswith("cart_item")
            )
        ),
        salt=dict(
            run=salt["run_id"],
            text=salt["text"],
            cart=salt["cart"],
            tools=[e["event_type"] for e in selected if e["run"] == salt["run_id"]],
        ),
    )


def create(products=(SALT, OTHER)):
    from app.conversation.sessions import sessions

    aid = uid("bench")
    ids = [uid("ci"), uid("ci")]
    with db() as d:
        d.insert(
            "accounts",
            account_id=aid,
            username=aid,
            password_hash="!",
            display_name="工具诊断",
            role="user",
        )
        for item, pid in zip(ids, products, strict=True):
            d.insert(
                "cart_items",
                cart_item_id=item,
                account_id=aid,
                product_id=pid,
                sku_id="sku_" + pid,
                quantity=1,
                selected=1,
            )
    return aid, sessions(aid, "", "POST", {}, {})["session_id"], ids


class Script:
    enabled = True

    def __init__(self, outputs):
        self.outputs = iter(outputs)

    async def chunks(self, messages, role):
        s = next(self.outputs)
        yield s[:9]
        yield s[9:]

    async def structured(self, *args):
        return {}


def tool(name, **args):
    return js(dict(type="tool_call", tool=name, arguments=args))


def final(text):
    return "<final>" + text + "</final>"


async def run(user, q, action, outputs, client=None, drop=False):
    aid, sid, _ = user

    with db() as d:
        initial = {
            r["product_id"]: [r["quantity"], r["selected"]]
            for r in d.all("select * from cart_items where account_id=%s", aid)
        }

    async def plan(*args):
        return dict(
            _plan("cart_service", q), slots={"action": action}, keep=0, direct_answer=""
        )

    real = orchestrator.execute

    def execute(*args):
        result = real(*args)
        if drop and args[0] == "delete_cart_item":
            raise TimeoutError("synthetic response loss after commit")
        return result

    with (
        patch.object(orchestrator, "case_plan", plan),
        patch.object(orchestrator, "execute", execute),
    ):
        t0 = time.monotonic()
        events = []
        timeline = []
        async for f in await stream(
            dict(account_id=aid, status="active", role="user"),
            sid,
            dict(content=q, client_message_id=client or uid("msg")),
            Script(outputs),
        ):
            e = json.loads(f.split("data: ", 1)[1])
            ms = round((time.monotonic() - t0) * 1000)
            events.append(e)
            item = dict(ms=ms, type=e["type"])
            part = e.get("block") or e.get("part") or {}
            if part.get("type"):
                item["block"] = part["type"]
                if part["type"] == "cart_state" and "cart" in part:
                    snap = {
                        x["productId"]: [x["quantity"], int(x["selected"])]
                        for x in part["cart"]["items"]
                    }
                    item["changed"] = snap != initial
            if e["type"] == "text_delta" and (e.get("delta") or "").strip():
                item["text"] = True
            timeline.append(item)
    rid = events[0]["run_id"]
    with db() as d:
        cart = {
            r["product_id"]: [r["quantity"], r["selected"]]
            for r in d.all("select * from cart_items where account_id=%s", aid)
        }
        state = d.one("select status from agent_runs where run_id=%s", rid)["status"]
        tools = d.all(
            "select event_type,status,error from agent_trace_events where run_id=%s and stage='tools' order by created_at,trace_event_id",
            rid,
        )
    first_text = next((x["ms"] for x in timeline if x.get("text")), None)
    first_receipt = next(
        (x["ms"] for x in timeline if x.get("block") == "cart_state" and x.get("changed")),
        None,
    )
    message_end = next(
        (x["ms"] for x in timeline if x["type"] == "message_end"), None
    )
    return dict(
        run=rid,
        status=state,
        tools=tools,
        answer="".join(e["delta"] for e in events if e["type"] == "text_delta"),
        cart=cart,
        duplicate=any(e.get("stage") == "duplicate_message" for e in events),
        initial=initial,
        timeline=timeline,
        first_text_ms=first_text,
        first_receipt_ms=first_receipt,
        text_before_receipt=bool(
            first_text is not None
            and first_receipt is not None
            and first_text < first_receipt
        ),
        message_end_ms=message_end,
    )


async def main():
    if (
        os.getenv("SHOP_DB") != "xzxg_bench_v1"
        or os.getenv("SHOP_PORT_DB", "13306") != "13306"
    ):
        raise RuntimeError("只允许专用测试库")
    os.environ.update(
        SHOP_PROTOCOL="v2",
        SHOP_CART_PROMPT="p3",
        SHOP_MEMORY_ACCOUNTS="",
        SHOP_MEMORY_PERSIST="0",
        SHOP_MEMORY_PREFERENCES="0",
    )
    with db() as d:
        if d.one("select count(*) n from products")["n"] != 5000:
            raise RuntimeError("catalog mismatch")
        raw = json.loads(
            d.one(
                "select metadata_json from agent_trace_events where run_id=%s and stage='react.step.1'",
                OLD,
            )["metadata_json"]
        )["raw_output"]
    out = {k: archive(k) for k in ["qwen4-cart-p3", "route-full-cases-01"]}
    assert out["qwen4-cart-p3"]["salt"]["run"] == OLD
    other = create()

    def delete(item):
        return tool("delete_cart_item", cart_item_id=item)

    def update(item, n):
        return tool("update_cart_item", cart_item_id=item, quantity=n)

    for key in (
        "original",
        "missing",
        "wrong",
        "right",
        "foreign",
        "readonly",
        "field",
        "quantity",
        "bad_args",
        "retry",
        "changed",
        "partial",
        "limit",
        "lost",
        "negative",
        "deny_control",
        "bad_recover",
    ):
        u = create()
        a, b = u[2]
        q, action = QUERY, "remove"
        ok = final("已删除食盐。")
        script = [raw]
        if key == "missing":
            script = [delete("missing"), ok]
        if key == "wrong":
            script = [delete(b), ok]
        if key == "right":
            script = [delete(a), ok]
        if key == "foreign":
            script = [delete(other[2][0]), final("未删除。")]
        if key == "readonly":
            q, action, script = (
                "只看一下购物车，不要删除。",
                "view",
                [delete(a), final("未删除。")],
            )
        if key == "field":
            q, action, script = (
                "只勾选食盐，不改数量。",
                "select",
                [
                    tool("update_cart_item", cart_item_id=a, selected=True, quantity=8),
                    final("已勾选。"),
                ],
            )
        if key in {"quantity", "bad_args", "changed", "retry"}:
            q, action = "把购物车里的食盐改成2件。", "update"
            script = {
                "quantity": [update(a, 8)],
                "bad_args": [update(a, 0)],
                "changed": [update(a, 2), update(a, 3)],
                "retry": [update(a, 2), update(a, 2)],
            }[key] + [final("已改成2件。")]
        if key == "partial":
            q, script = (
                "把购物车中的食盐和晾衣机都删掉。",
                [delete(a), delete("missing"), final("都删除了。")],
            )
        if key == "limit":
            script = [tool("get_cart")] * 7
        if key == "lost":
            script = [delete(a), ok]
        if key == "negative":
            q, script = "不要把我购物车里面的食盐删掉。", [delete(a), ok]
        if key == "deny_control":
            q, action, script = (
                "不要把我购物车里面的食盐删掉。",
                "none",
                [delete(a), final("未删除。")],
            )
        if key == "bad_recover":
            q, action, script = (
                "把购物车里的食盐改成2件。",
                "update",
                [update(a, 0), update(a, 2), final("已改成2件。")],
            )
        if key not in {"original", "limit"}:
            script.insert(0, tool("get_cart"))
        client = uid("client")
        out[key] = await run(u, q, action, script, client, key == "lost")
        if key == "right":
            out["same_key"] = await run(u, q, action, [], client)
            try:
                out["different_body"] = await run(
                    u, "把晾衣机改成3件。", "update", [], client
                )
            except ShopError as exc:
                if exc.status_code != 409:
                    raise
                out["different_body"] = dict(status=409, code=exc.detail["code"])
        if key == "lost":
            out["lost_replay"] = await run(u, q, action, [], client)
    from scripts.bench.shopping import tasks

    for case in tasks():
        if "initial" not in case:
            continue
        u = create(case["initial"])
        item = u[2][0]
        qty = case["qty"]
        action = "remove" if not qty else "deselect" if qty < 0 else "update"
        write = (
            delete(item)
            if not qty
            else tool("update_cart_item", cart_item_id=item, selected=False)
            if qty < 0
            else update(item, qty)
        )
        out[case["id"]] = await run(
            u,
            case["turns"][0],
            action,
            [tool("get_cart"), write, final("模型自由文案")],
        )
    path = ROOT / os.getenv("SHOP_DIAG_DIR", "tool-diagnosis-01")
    path.mkdir(exist_ok=True)
    tag = os.getenv("SHOP_DIAG_TAG", "")
    prefix = f"audit_{tag}_" if tag else "audit_"
    file = path / (prefix + uid("audit") + ".json")
    file.write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")
    print(file)
    if os.getenv("SHOP_CART_RECEIPT", "1") == "1":
        verify(out)
    else:
        print("legacy receipt mode: skip assertions")
    for k, v in out.items():
        if "cart" in v:
            print(
                k,
                v["status"],
                v["cart"].get(SALT),
                v["cart"].get(OTHER),
                v["answer"][:14],
                [x["status"] for x in v["tools"]],
            )
        else:
            print(k, v)


def verify(out):
    from scripts.bench.shopping import tasks

    for case in tasks():
        if "initial" not in case:
            continue
        target, guard = case["initial"]
        qty = case["qty"]
        expected = {guard: [1, 1]}
        if qty:
            expected[target] = [max(1, qty), int(qty > 0)]
        row = out[case["id"]]
        assert (
            row["cart"] == expected
            and row["answer"].startswith("已")
            and "模型自由文案" not in row["answer"]
        ), (case["id"], row)
    for key in (
        "original",
        "missing",
        "wrong",
        "foreign",
        "readonly",
        "field",
        "quantity",
        "bad_args",
        "negative",
        "deny_control",
    ):
        row = out[key]
        assert row["cart"] == {SALT: [1, 1], OTHER: [1, 1]} and row[
            "answer"
        ].startswith("未执行"), (key, row)
    for key in ("changed", "retry", "bad_recover"):
        assert (
            out[key]["cart"] == {SALT: [2, 1], OTHER: [1, 1]}
            and "2件" in out[key]["answer"]
        )
    for key in ("right", "lost", "lost_replay", "same_key", "partial"):
        assert out[key]["cart"] == {OTHER: [1, 1]} and "已删除" in out[key]["answer"]
    assert "其余" in out["partial"]["answer"]
    assert out["different_body"]["status"] == 409
    for orig, copy in (("right", "same_key"), ("lost", "lost_replay")):
        assert (
            out[copy]["duplicate"]
            and out[orig]["run"] == out[copy]["run"]
            and out[orig]["answer"] == out[copy]["answer"]
        )
    assert out["limit"]["status"] == "failed" and len(out["limit"]["tools"]) == 6
    print("verified 20 fault/control/replay requests + 10 positive cases")


if __name__ == "__main__":
    asyncio.run(main())
