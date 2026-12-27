"""仅使用模拟 HTTP，核对供应商隔离、协议和计费。"""

import asyncio
import json

import httpx
import pytest

from app.llm.client import Model
from scripts.bench.report import usage


def test_dmx_isolation(monkeypatch):
    monkeypatch.setenv("SHOP_LLM_PROVIDER", "dmxapi")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-deep")
    monkeypatch.delenv("DMXAPI_API_KEY", raising=False)
    assert not Model().enabled
    monkeypatch.setenv("SHOP_LLM_PROVIDER", "invalid")
    with pytest.raises(ValueError):
        Model()


@pytest.mark.parametrize(
    "provider,role",
    [
        ("deepseek", "planner_route"),
        ("dmxapi", "planner_route"),
        ("dmxapi", "react_guide"),
        ("dmxapi", "followups"),
    ],
)
def test_stream(monkeypatch, provider, role):
    monkeypatch.setenv("SHOP_LLM_PROVIDER", provider)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-deep")
    monkeypatch.setenv("DMXAPI_API_KEY", "test-dmx")
    frames = []

    def handler(request):
        b = json.loads(request.content)
        assert b["stream_options"]["include_usage"]
        if provider == "dmxapi":
            assert (
                request.url.host == "www.dmxapi.cn"
                and request.headers["authorization"] == "Bearer test-dmx"
            )
            assert b["model"] == "qwen3.8-flash" and b["enable_thinking"] is False
            assert ("response_format" in b) == (role == "planner_route")
            assert "thinking" not in b
        else:
            assert (
                request.url.host == "api.deepseek.com"
                and request.headers["authorization"] == "Bearer test-deep"
            )
            assert "thinking" in b and "enable_thinking" not in b
        payload = [
            dict(choices=[dict(delta=dict(content="ok"))]),
            dict(choices=[], usage=dict(total_tokens=12, cost="¥0.00012")),
        ]
        return httpx.Response(
            200,
            text="".join("data: " + json.dumps(x) + "\n\n" for x in payload)
            + "data: [DONE]\n\n",
        )

    orig = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: orig(transport=httpx.MockTransport(handler), **kw),
    )
    model = Model(on_usage=lambda r, m, u: frames.append(dict(model=m, **u)))

    async def read():
        return [
            x async for x in model.chunks([dict(role="system", content="test")], role)
        ]

    assert asyncio.run(read()) == ["ok"]
    assert len(frames) == 1
    if provider == "dmxapi":
        assert usage([dict(usage=frames, roles=[role])])["recorded_cny"] == 0.00012
