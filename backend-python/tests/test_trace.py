"""对照 Go 的追踪结构，验证隐私、失败路径与任务隔离。"""

import asyncio
import hashlib
import json
import os
import shutil
import subprocess

import pytest

from app.agent.trace_schema import metadata, tool_payload
from app.core.settings import ROOT
from app.core.telemetry import current_trace, record
from app.llm.observability import llm_call, prompt_fields


def test_redaction_and_digest():
    messages = [
        dict(
            role="user",
            content="手机🔍 api_key=sample-private Authorization: Bearer fake-credential",
        )
    ]
    fields = prompt_fields(messages, 0.1)
    expected = hashlib.sha256(
        ("user\n" + messages[0]["content"] + "\n---\n").encode()
    ).hexdigest()
    assert fields["prompt_hash"] == "sha256:" + expected
    assert fields["prompt_chars"] == len(messages[0]["content"])
    fields["raw_output"] = '{"password":"sample-private"}'
    data = metadata("planner.route", "llm_call", "model", "ok", 10, fields)
    assert "sample-private" not in json.dumps(
        data
    ) and "fake-credential" not in json.dumps(data)
    assert "sample-private" in messages[0]["content"]
    assert (
        metadata("tools", "a", "", "ok", 0, {"arguments": {"token": "fake"}})["input"][
            "arguments"
        ]["token"]
        == "******"
    )


def test_image_and_knowledge():
    image = tool_payload(
        "search_image_products",
        {},
        {"result": {"durations": {"embedding_ms": 33, "vector_search_ms": 21}}},
        60,
        False,
    )
    assert image["result"]["embedding_ms"] == 33 and image["result"]["search_ms"] == 21
    assert tool_payload(
        "search_knowledge", {}, {"result": {"items": [{"chunkId": "id"}]}}, 0, True
    )["chunk_ids"] == ["id"]


def test_trace_isolation_and_failure():
    async def request(name):
        rows = []

        async def sink(stage, event, meta, ms, **kw):
            rows.append((stage, kw))

        token = current_trace.set(sink)
        try:
            await asyncio.to_thread(lambda: asyncio.run(record(name, "search", {})))
            with pytest.raises(TimeoutError):
                async with llm_call(name, "local", []):
                    raise TimeoutError("secret")
            assert rows == [
                (name, {}),
                (name, dict(status="failed", model="local", error="TimeoutError")),
            ]
        finally:
            current_trace.reset(token)

    async def run():
        await asyncio.gather(request("one"), request("two"))

    asyncio.run(run())


@pytest.mark.skipif(not shutil.which("go"), reason="对照原始 Trace Schema 需要 Go")
def test_go_trace_schema(tmp_path):
    """将同一批无敏感信息的事件交给原 Go 函数和 Python 实现，逐字段比较。"""
    source = (ROOT / "backend/src/agent/trace_schema.go").read_text("utf8")
    (tmp_path / "schema.go").write_text(
        source.replace("package agent", "package main", 1), "utf8"
    )
    (tmp_path / "main.go").write_text(
        """package main
import("encoding/json";"os")
func main() {
 var inputs []struct{Stage,Event,Model,Status string; MS int64; Data map[string]any}
 if err:=json.NewDecoder(os.Stdin).Decode(&inputs);err!=nil{panic(err)}
 out:=json.NewEncoder(os.Stdout)
 for _,x:=range inputs{if err:=out.Encode(traceMetadata(x.Stage,x.Event,x.Model,x.Status,x.MS,x.Data));err!=nil{panic(err)}}
}
""",
        "utf8",
    )
    events = [
        ("run", "start", {}),
        (
            "query",
            "normalized",
            dict(original_query="图", normalized_query="图片", attachment_count=1),
        ),
        ("planner", "selected", dict(route="guide", intent="compare")),
        (
            "memory",
            "applied",
            dict(
                used_record_ids=["r"],
                referenced_product_ids=["p"],
                memory_summary="手机",
            ),
        ),
        (
            "planner.route",
            "llm_call",
            dict(
                messages=[],
                temperature=0.1,
                prompt_hash="h",
                prompt_chars=1,
                raw_output="{}",
                raw_length=2,
            ),
        ),
        (
            "tools.search_products.rerank",
            "rerank",
            dict(
                query="手机",
                product_ids=["a"],
                candidate_product_ids=["a", "b"],
                dropped_product_ids=["b"],
            ),
        ),
        (
            "tools",
            "search_products",
            dict(
                arguments={"limit": 1},
                result={"items": []},
                result_item_count=0,
                result_truncated=False,
            ),
        ),
        ("skills", "order_help", dict(blocks=[], blocks_json="[]")),
        ("risk", "blocked", dict(code="risk")),
        ("react.final_format", "format_check", dict(filtered_output="结果")),
        ("run", "completed", dict(ok=True)),
    ]
    cases = [
        dict(
            stage=s,
            event=e,
            model="m" if e == "llm_call" else "",
            status="blocked" if s == "risk" else "ok",
            ms=3,
            data=d,
        )
        for s, e, d in events
    ]
    result = subprocess.run(
        ["go", "run", "main.go", "schema.go"],
        cwd=tmp_path,
        input=json.dumps(cases).encode(),
        capture_output=True,
        timeout=90,
        env=dict(os.environ, GO111MODULE="off", GOTOOLCHAIN="local", GOPROXY="off"),
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    expected = [json.loads(row) for row in result.stdout.splitlines()]
    assert expected == [
        metadata(c["stage"], c["event"], c["model"], c["status"], c["ms"], c["data"])
        for c in cases
    ]
