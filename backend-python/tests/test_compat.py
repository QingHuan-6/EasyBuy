import asyncio
import copy
import json

import httpx
import pytest

from app.agent.orchestrator import ShopAgent
from app.backoffice import dashboard
from app.configcenter import configuration as config
from app.core.errors import ShopError
from app.ingest import documents as ingest
from app.rag import indexing, ranking
from app.speech.tts import Speech


def test_html_json_faq():
    _, content, kind = ingest.parse(
        dict(source_type="html", html="<script>no</script><h1>跑鞋</h1><p>足弓支撑</p>")
    )
    assert (content, kind) == ("跑鞋\n足弓支撑", "web_article")
    assert (
        ingest.parse(
            dict(source_type="json", json_text='{"product":{"notes":["316不锈钢"]}}')
        )[1]
        == "product.notes[0]: 316不锈钢"
    )
    chunks = ingest.split("帮助", "问：退款？\n答：可以。\nQ: 配送？\nA: 包邮。", "faq")
    assert chunks == [
        ("帮助 / FAQ", "问：退款？\n答：可以。"),
        ("帮助 / FAQ", "Q: 配送？\nA: 包邮。"),
    ]
    text = "x" * 700 + "y" * 100 + "z" * 20
    assert list(ingest.split_block(text)) == [text[:800], text[700:]]
    with pytest.raises(ShopError):
        ingest.fetch("http://127.0.0.1/")


def test_configs(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "path", tmp_path / "settings.json")
    monkeypatch.setattr(config, "nacos", "")
    monkeypatch.setattr(config, "cfg", copy.deepcopy(config.cfg))
    key = "retrieval.vector.min_score"
    config.configs(key, dict(value="0.37"), {})
    config.cfg[key]["config_value"] = "0.5"
    config.restore()
    assert config.value(key) == "0.37"
    with pytest.raises(ShopError):
        config.configs("ai.deepseek.api_key", dict(value="private"), {})
    assert "private" not in config.path.read_text("utf8")
    with pytest.raises(ValueError):
        config.configs(key, dict(value="abc"), {})


def test_nacos(monkeypatch, tmp_path):
    calls = []

    def handler(req):
        calls.append(req)
        if req.method == "POST":
            return httpx.Response(200, text="true")
        if "rag-config" in str(req.url):
            return httpx.Response(
                200,
                json={
                    "configs": [
                        dict(config_key="retrieval.vector.top_n", config_value="19")
                    ]
                },
            )
        return httpx.Response(404)

    monkeypatch.setattr(config, "cfg", copy.deepcopy(config.cfg))
    monkeypatch.setattr(
        config, "client", httpx.Client(transport=httpx.MockTransport(handler))
    )
    monkeypatch.setattr(config, "path", tmp_path / "settings.json")
    monkeypatch.setattr(config, "nacos", "http://test.invalid")
    config.refresh()
    assert config.value("retrieval.vector.top_n") == "19"
    config.configs("retrieval.vector.top_n", dict(value="25"), {})
    assert b"rag-config" in calls[-1].content and b"api_key" not in calls[-1].content


def test_dashboard_variants(tmp_path):
    f = tmp_path / "run.json"
    f.write_text(
        json.dumps(
            dict(
                variants=[
                    dict(total=3, hits=2, hit_rate_at_k=2 / 3, mrr=m, results=[m])
                    for m in [0.3, 0.5]
                ]
            )
        )
    )
    assert dashboard.report(f, True)["results"] == [0.5]
    assert dashboard.report(f)["hits"] == 2
    assert len(dashboard.dashboard("")["tools"]) == 7


def test_blocks():
    events = []

    async def send(kind, **data):
        events.append((kind, data))

    async def replay():
        agent = ShopAgent(None, {}, {}, "", [], [], send, None)
        agent.output.cards["p_1"] = {"productId": "p_1"}
        for c in '你好<buyer>忽略</buyer><item>p_1</item><item>p_1</item><item>p_fake</item><discount_preview>{"summary":{"total_amount":"100"}}</discount_preview>':
            await agent.output.render(c)
        await agent.output.render("", True)

    asyncio.run(replay())
    assert "".join(e["delta"] for k, e in events if k == "text_delta") == "你好"
    assert (
        sum(
            k == "content_delta" and e["part"]["type"] == "product_card"
            for k, e in events
        )
        == 1
    )
    assert events[-1][1]["block"]["title"] == "优惠试算"


def test_optional_filter(monkeypatch):
    class Fake:
        enabled = True

        async def structured(self, prompt, q, role):
            assert role == "product_filter"
            return dict(relevant_product_ids=["fake", "a", "a"], reason="仅保留 a")

    monkeypatch.setattr("app.llm.Model", Fake)
    cards = [
        dict(
            productId=k,
            name="小米手机",
            brand="小米",
            categoryId="phone",
            merchantName="",
            tags=[],
            riskNotes=[],
            sellingPoints=[],
            recommendReason="",
        )
        for k in ["a", "b"]
    ]
    kept, dropped, _ = ranking.relevant("手机", dict(llm_filter_enabled=True), cards)
    assert kept == cards[:1] and dropped == ["b"]
    monkeypatch.setitem(
        config.cfg["retrieval.product.lexical_guard.enabled"], "config_value", "true"
    )
    assert ranking.relevant("保温杯", {}, cards)[0] == []


def test_speech_disabled(monkeypatch):
    monkeypatch.setenv("TTS_PROVIDER", "xunfei")
    monkeypatch.setenv("XUNFEI_TTS_ENABLED", "false")
    with pytest.raises(ShopError) as error:
        asyncio.run(Speech().synthesize(dict(text="test")))
    assert error.value.status_code == 501


@pytest.mark.parametrize("provider", ["xunfei", "doubao"])
def test_speech_mock(monkeypatch, provider):
    monkeypatch.setenv("TTS_PROVIDER", provider)
    for k in ("APP_ID", "API_KEY", "API_SECRET", "ENABLED"):
        monkeypatch.setenv(provider.upper() + "_TTS_" + k, "true")
    speech = Speech()

    async def fake(text, voice):
        assert text == "测试" and voice == "demo"
        return b"audio"

    monkeypatch.setattr(speech, "request_" + provider, fake)
    from types import SimpleNamespace

    from app.httpapi.routers.speech import synthesize

    monkeypatch.setattr("app.httpapi.routers.speech.Speech", lambda: speech)
    response = asyncio.run(
        synthesize(SimpleNamespace(size=40, body=dict(text="测试", voice="demo")))
    )
    assert response.body == b"audio" and response.headers["cache-control"] == "no-store"


def test_index_write_boundary(monkeypatch):
    monkeypatch.setattr(indexing.rag, "MILVUS", "http://127.0.0.1:19531")
    with pytest.raises(RuntimeError):
        indexing.sync()


def test_incremental_index(monkeypatch):
    state = {}

    def vector(kind, op, **args):
        if op == "entities/manifest":
            return dict(state)
        if op == "entities/upsert":
            for item in args["data"]:
                state[item["chunk_id"]] = item["digest"]
        if op == "entities/delete":
            for key in args["ids"]:
                state.pop(key)

    monkeypatch.setattr(indexing.rag, "vector", vector)
    monkeypatch.setattr(
        indexing.rag, "post", lambda *a: dict(data=[dict(index=0, embedding=[1])])
    )
    rows = {"k": dict(chunk_id="k", text="a")}
    assert indexing.reconcile("knowledge", rows)["updated"] == 1
    assert indexing.reconcile("knowledge", rows)["updated"] == 0
    rows["k"]["text"] = "b"
    assert indexing.reconcile("knowledge", rows)["updated"] == 1
    assert indexing.reconcile("knowledge", {})["deleted"] == 1 and not state
