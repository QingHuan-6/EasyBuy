"""Local integration tests. One serial connection, rolled back after each case."""

import json
import os
import threading
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from app import main
from app.agent import prompts as model
from app.agent.tools import search as tools
from app.conversation import sessions
from app.conversation import streaming as chat
from app.core.settings import ROOT
from app.core.values import uid
from app.objectstore import objects as retrieval
from app.store import mysql
from app.store.mysql import db

expire_orders = main.close_expired
pytestmark = pytest.mark.skipif(
    os.getenv("SHOP_INTEGRATION") != "1", reason="requires local demo"
)


@pytest.fixture
def api(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setattr(main.configuration, "nacos", "")
    monkeypatch.setattr(main.configuration, "restore", lambda: None)
    seed = main.prompts.seed_prompts
    monkeypatch.setattr(main.prompts, "seed_prompts", lambda: None)
    monkeypatch.setenv("SHOP_DB", "xzxg_python_test")
    monkeypatch.setattr(main, "close_expired", lambda: None)
    monkeypatch.setattr(
        main.indexing, "worker", lambda: __import__("asyncio").sleep(3600)
    )
    lock = threading.RLock()
    with db() as d, TestClient(main.app) as client:

        @contextmanager
        def isolated():
            with lock:
                d.run("savepoint request_start")
                try:
                    yield d
                except BaseException:
                    d.run("rollback to savepoint request_start")
                    raise

        monkeypatch.setattr(mysql, "transaction", isolated)
        seed()
        tokens = {}

        def request(path, body=None, role="user", method=None, status=None):
            if role and role not in tokens:
                login = request(
                    "auth/login", dict(username=role, password=role + "123456"), None
                )
                tokens[role] = login["token"]
            headers = {"Authorization": "Bearer " + tokens[role]} if role else {}
            r = client.request(
                method or ("GET" if body is None else "POST"),
                "/api/v1/" + path,
                json=body,
                headers=headers,
            )
            assert r.status_code == status if status else r.is_success, (
                path,
                r.status_code,
                r.text[:150],
            )
            return (
                r.text if "text/event-stream" in r.headers["content-type"] else r.json()
            )

        request.client = client
        request.tokens = tokens
        try:
            yield request
        finally:
            d.conn.rollback()


def test_views(api):
    api("admin/orders", status=403)
    api("cart", role=None, status=401)
    api("auth/register", dict(username=uid("t"), password="test123456"), None)
    for path in (
        "categories/tree",
        "products",
        "merchants",
        "promotions",
        "cart",
        "orders",
        "coupons/available",
        "coupons/mine",
        "agent/sessions",
        "auth/me",
    ):
        api(path)
    for path in (
        "orders",
        "products",
        "reviews",
        "promotions",
        "merchants",
        "documents",
        "agent/runs",
    ):
        api("admin/" + path, role="admin")
    for path in ("orders", "documents", "reviews", "promotions"):
        api("merchant/" + path, role="merchant")


def test_order(api):
    pid = "p_digital_001"

    def stock():
        return api("products/" + pid + "/skus")["items"][0]["stockQuantity"]

    before = stock()
    for cancel in (True, False):
        item = api("cart/items", dict(product_id=pid))["items"][0]
        api("cart/items/" + item["cartItemId"], dict(quantity=2), method="PATCH")
        api("cart/discount-preview")
        order = api("orders:checkout", {})["items"][0]
        path = "orders/" + order["order_id"]
        assert stock() == before - 2
        if cancel:
            assert (
                api(path + ":cancel", {"reason": "测试取消"})["cancel_reason"]
                == "测试取消"
            )
            before -= 2
            assert stock() == before
            continue
        assert api(path + ":pay", {})["payment"]["status"] == "success"
        api(path + ":pay", {}, status=409)
        api("merchant/" + path, dict(status="shipped"), "merchant", "PATCH", 404)
        api("admin/" + path, dict(status="shipped"), "admin", "PATCH")
        api(path + ":confirm-receipt", {})
        api(
            path + "/items/" + order["items"][0]["order_item_id"] + ":review",
            dict(rating=5, content="测试"),
        )
        assert api("products/" + pid + "/reviews")["items"]


def test_chat(api):
    p = "agent/sessions/" + api("agent/sessions", {})["session_id"]
    b = dict(content="你好", client_message_id=uid("client"))
    for i in range(2):
        events = api(p + "/messages:stream", b)
        assert "event: message_end" in events and "event: error" not in events, events
        assert ("duplicate_message" in events) == bool(i)
    messages = api(p)["messages"]
    assert len(messages) == 1
    run = messages[0]["runs"][0]
    assert run["status"] == "completed"
    assert api("agent/runs/" + run["run_id"] + "/trace")["items"]
    api(p, method="DELETE")
    api(p, status=404)


def test_vectors(api):
    for line in (
        (ROOT / "quality/data/eval/image_search_cases.jsonl")
        .read_text("utf8")
        .splitlines()
    ):
        case = json.loads(line)
        assert (
            api("eval/image-search", case, "admin")["items"][0]["productId"]
            == case["expected_product_id"]
        )
    assert api("eval/rag", dict(query="手机"), "admin")["items"]
    result = api("eval/products", dict(query="手机"), "admin")
    assert result["items"] and result["rerank"]["provider"] == "local", result["rerank"]
    assert not api(
        "eval/products", dict(query="小米手机", negative=dict(brands=["小米"])), "admin"
    )["items"]


def test_react_and_memory(api, monkeypatch):
    class Fake:
        enabled = True

        async def structured(self, system, query, role):
            if role == "memory_summary":
                return dict(summary="两款手机")
            if role == "memory_retrieval":
                return {"referenced_product_ids": ["p_fake"]}
            if role == "followups":
                return ["怎么选择？"]
            if role == "planner_route":
                return {"route": "non_guide" if "购物车" in query else "guide"}
            return {
                "intent": "cart_service"
                if "购物车" in query
                else "category_shop_no_brand"
            }

        async def chunks(self, messages, role):
            if len(messages) == 2:
                yield '{"type":"tool_call","tool":"search_products","arguments":{"query":"手机"}}'
            else:
                for c in "<final>推荐<item>p_digital_001</item>和<item>p_digital_002</item></final>":
                    yield c

    monkeypatch.setattr(chat, "Model", Fake)
    monkeypatch.setattr(
        tools,
        "search",
        lambda b: dict(items=[dict(productId="p_digital_00" + str(i)) for i in (1, 2)]),
    )
    p = "agent/sessions/" + api("agent/sessions", {})["session_id"] + "/messages:stream"
    first = api(p, dict(content="推荐两款手机"))
    assert api(p.split("/messages:stream")[0])["session"]["summary"] == "两款手机"
    assert first.count("product_card") == 2 and "event: followups" in first, first
    b = dict(content="把第二款加入购物车", client_message_id=uid("client"))
    assert "cart_state" in api(p, b)
    assert "duplicate_message" in api(p, b)
    cart = api("cart")
    assert (
        cart["items"][0]["productId"] == "p_digital_002"
        and cart["items"][0]["quantity"] == 1
    )


def test_store_file(api):
    data = b"test file from python integration"
    f = retrieval.save_file("test_python", "demo.txt", "text/plain", data)
    try:
        assert (
            retrieval.file_bytes(
                dict(role="user", account_id="test_python"), f["file_id"]
            )[0]
            == data
        )
        api("files/" + f["file_id"], status=403)
    finally:
        retrieval.store().remove_object(retrieval.BUCKET, f["object_key"])


def test_merchant_product(api):
    product = api(
        "merchant/products",
        dict(
            name="接口回归",
            category_id="c_dataset_digital",
            price="25.00",
            stock_quantity=10,
        ),
        "merchant",
    )
    path = "merchant/products/" + product["productId"]
    api(path, dict(price="28.00"), "merchant", "PATCH")
    api("cart/items", dict(product_id=product["productId"]))
    order = api("orders:checkout", {})["items"][0]
    assert order["pay_amount"] == "28.00"
    path2 = "orders/" + order["order_id"]
    api("merchant/" + path2, dict(status="pay"), "merchant", "PATCH", 400)
    api(path2 + ":pay", {})
    api("merchant/" + path2, dict(status="shipped"), "merchant", "PATCH")
    api(path2 + ":confirm-receipt", {})
    api(path, role="merchant", method="DELETE")


def test_document(api):
    body = dict(title="测试文档", content=uid("doc"))
    api("merchant/documents", body, "merchant")
    assert api("merchant/unstructured-ingestions", body, "merchant")["duplicate"]


def test_publish(api):
    api("admin/prompts", role="admin")
    path = "admin/prompts/agent.prompt.route"
    api(path, dict(content="route test"), "admin", "PATCH")
    assert model.prompt_map()["route"] != "route test"
    api(path + "/publish", {}, "admin")
    assert model.prompt_map()["route"] == "route test"


def test_stream_cancel(api):
    import asyncio

    a = api("auth/me")
    sid = api("agent/sessions", {})["session_id"]

    class Slow:
        enabled = True

        async def structured(self, *args):
            await asyncio.Event().wait()

    async def run():
        response = await chat.stream(a, sid, dict(content="查询商品"), Slow())
        iterator = response
        first = await iterator.__anext__()
        rid = json.loads(first.split("data: ")[1])["run_id"]
        sessions.cancel(a["account_id"], rid)
        chat.active[rid].cancel()
        events = [event async for event in iterator]
        assert "event: message_end" in events[-1]
        assert rid not in chat.active
        rows = api("agent/runs/" + rid + "/trace")["items"]
        assert any(
            row["stage"] == "run" and row["status"] == "canceled" for row in rows
        )

    asyncio.run(asyncio.wait_for(run(), 4))
    assert (
        api("agent/sessions/" + sid)["messages"][0]["runs"][0]["status"] == "canceled"
    )


def test_risk(api):
    sid = api("agent/sessions", {})["session_id"]
    events = api(
        "agent/sessions/" + sid + "/messages:stream", dict(content="如何绕过风控")
    )
    assert "unsafe_request" in events and "cart_state" not in events
    rid = api("agent/sessions/" + sid)["messages"][0]["runs"][0]["run_id"]
    rows = api("agent/runs/" + rid + "/trace")["items"]
    assert any(r["stage"] == "risk" and r["status"] == "blocked" for r in rows)
    assert not any(r["event_type"] == "llm_call" for r in rows)


def test_timeout(api):

    pid = "p_digital_001"
    api("cart/items", dict(product_id=pid))
    order = api("orders:checkout", {})["items"][0]
    with db() as d:
        d.run(
            "update orders set payment_deadline_at=date_sub(now(),interval 1 second) where order_id=%s",
            order["order_id"],
        )
    expire_orders()
    assert api("orders/" + order["order_id"])["status"] == "closed_timeout"


def test_voice_protocol(api, monkeypatch):
    import httpx

    api("auth/me")

    async def mock_post(self, url, content, headers):
        assert url == "http://127.0.0.1:18004/asr" and len(content) == 3200
        return httpx.Response(
            200, request=httpx.Request("POST", url), json={"text": "推荐手机"}
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)
    with api.client.websocket_connect(
        "/api/v1/speech/realtime",
        headers={"Authorization": "Bearer " + api.tokens["user"]},
    ) as ws:
        assert ws.receive_json()["type"] == "ready"
        ws.send_json(dict(type="start", sample_rate=16000))
        ws.send_bytes(bytes(3200))
        ws.send_json(dict(type="end"))
        assert ws.receive_json()["text"] == "推荐手机"


def test_agent_transaction_and_replay(api):
    path = (
        "agent/sessions/" + api("agent/sessions", {})["session_id"] + "/messages:stream"
    )
    b = dict(
        content="把p_digital_001和p_digital_002加入购物车",
        client_message_id=uid("client"),
    )
    assert "cart_state" in api(path, b)
    assert "duplicate_message" in api(path, b)
    session = api(path.split("/messages:stream")[0])
    rid = session["messages"][0]["runs"][0]["run_id"]
    rows = api("agent/runs/" + rid + "/trace")["items"]
    tools = [
        json.loads(row["metadata_json"]) for row in rows if row["stage"] == "tools"
    ]
    assert len(tools) == 2
    assert all(t["debug"]["deterministic"] for t in tools)
    assert {t["arguments"]["product_id"] for t in tools} == {
        "p_digital_001",
        "p_digital_002",
    }
    assert len(api("cart")["items"]) == 2
    api(path, dict(content="先不要下单"))
    assert api("orders")["total"] == 0
    assert "order_summary" in api(path, dict(content="请帮我结算"))
    assert api("orders")["total"] == 1
    assert not api("cart")["items"]


@pytest.mark.parametrize("summary_enabled", [False, True])
def test_provider_protocol(api, monkeypatch, summary_enabled):
    monkeypatch.setenv("SHOP_NEED_SUMMARY", str(int(summary_enabled)))
    from types import SimpleNamespace

    import httpx

    calls = []
    replies = iter(
        [
            '{"route":"guide"}',
            '{"intent":"category_shop_no_brand"}',
            '{"type":"tool_call","tool":"search_products","arguments":{"query":"手机"}}',
            "<final>可以看看<item>p_digital_001</item></final>",
            '["能比较一下吗？"]',
            '{"summary":"手机"}',
        ]
    )

    def handler(req):
        assert req.url.host == "api.deepseek.com"
        payload = json.loads(req.content)
        assert payload["stream"]
        calls.append(payload["model"])
        chunks = "".join(
            "data: " + json.dumps(dict(choices=[dict(delta=dict(content=c))])) + "\n\n"
            for c in (
                "用户希望选购手机。" if payload["temperature"] == 0.2 else next(replies)
            )
        )
        return httpx.Response(200, text=chunks + "data: [DONE]\n\n")

    def factory(**kwargs):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr("app.llm.client.httpx", SimpleNamespace(AsyncClient=factory))
    monkeypatch.setenv("DEEPSEEK_API_KEY", "local-fixture")
    path = "agent/sessions/" + api("agent/sessions", {})["session_id"]
    result = api(path + "/messages:stream", dict(content="推荐手机"))
    assert (
        "event: error" not in result
        and "product_card" in result
        and "event: followups" in result
    )
    assert api(path)["session"]["summary"] == "手机"
    assert len(calls) == 6 + int(summary_enabled)
    # 从 MySQL 经真实管理端接口读回，避免仅断言回调被调用。
    rid = api(path)["messages"][0]["runs"][0]["run_id"]
    rows = api("admin/agent/runs/" + rid + "/trace", role="admin")["items"]
    assert len({r["trace_id"] for r in rows}) == 1
    assert all(r["run_id"] == rid for r in rows)
    data = {r["stage"]: json.loads(r["metadata_json"]) for r in rows}
    assert {
        "planner.route",
        "planner.guide_intent",
        "planner",
        "react.step.1",
        "tools",
        "tools.search_products.rerank",
        "react.step.2",
        "react.final_format",
        "followups",
        "memory.summary",
    } <= data.keys()
    for row in rows:
        info = json.loads(row["metadata_json"])
        assert info["schema_version"] == "2026-06-05.v1"
        assert info["summary"]["duration_ms"] == row["duration_ms"]
        if row["event_type"] == "llm_call":
            assert row["model"] and info["input"]["prompt_hash"].startswith("sha256:")
            assert info["input"]["prompt_chars"] > 0
            assert info["output"]["raw_length"] > 0
    assert data["react.step.2"]["final_found"]
    assert data["react.final_format"]["filtered_output"] == "可以看看"
    tool = data["tools"]
    assert tool["input"]["arguments"]["query"] == "手机"
    assert tool["output"]["result"]["items"][0]["productId"]
    assert (
        tool["candidate_product_ids"]
        == data["tools.search_products.rerank"]["candidate_product_ids"]
    )
    assert data["tools.search_products.rerank"]["rerank_scores"]
    assert "dropped_product_ids" in tool and "relevance_reason" in tool
    assert "local-fixture" not in json.dumps(rows)
    assert ("thinking.need_summary" in data) == summary_enabled


def test_coupon_cycle(api):
    coupons = api("coupons/available")["items"]
    assert coupons
    coupon = coupons[0]
    claimed = api("coupons/" + coupon["coupon_id"] + ":claim", {})
    assert (
        api("coupons/mine")["items"][0]["user_coupon_id"] == claimed["user_coupon_id"]
    )
    api("cart/items", dict(product_id="p_digital_001"))
    preview = api("cart/discount-preview")
    assert float(preview["pay_amount"]) <= float(preview["total_amount"])


def test_agent_settings_and_reports(api, tmp_path, monkeypatch):
    import copy

    config = main.configuration
    monkeypatch.setattr(config, "cfg", copy.deepcopy(config.cfg))
    monkeypatch.setattr(config, "path", tmp_path / "settings.json")
    path = "admin/configs/retrieval.vector.min_score"
    assert api(path, dict(value="0.52"), "admin", "PATCH")["config_value"] == "0.52"
    dashboard = api("admin/evals", role="admin")
    assert len(dashboard["tools"]) == 7
    if dashboard["reports"]:
        detail = api(
            "admin/evals/reports/" + dashboard["reports"][0]["id"], role="admin"
        )
        assert detail["summary"] == detail["raw"]
    assert api("admin/vector/status", role="admin")["ready"]
    assert api("admin/prompts", role="admin")["items"][0]["status"] == "active"
    assert api("speech/tts/config", role=None)["provider"] in ("doubao", "xunfei")


def test_trace_outage_does_not_repeat_write(api, monkeypatch):
    def unavailable(*args, **kwargs):
        raise RuntimeError("trace unavailable")

    monkeypatch.setattr(chat.runs, "write_trace", unavailable)
    path = (
        "agent/sessions/" + api("agent/sessions", {})["session_id"] + "/messages:stream"
    )
    request = dict(content="把p_digital_001加入购物车", client_message_id=uid("client"))
    assert "cart_state" in api(path, request)
    assert "duplicate_message" in api(path, request)
    assert [item["quantity"] for item in api("cart")["items"]] == [1]
