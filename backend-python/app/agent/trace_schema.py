"""与 Go agent/trace_schema.go 兼容的事件视图。只处理落库副本。"""

import re

from app.core.values import js

VERSION = "2026-06-05.v1"
KINDS = {
    "tools": "tool_call",
    "skills": "skill_call",
    "planner": "planner",
    "memory": "memory",
    "risk": "risk_check",
    "react.final_format": "final_output",
}
SECRET = re.compile(
    r"""(?i)((?:authorization["']?\s*[:=]\s*["']?(?:bearer\s+)?|(?:api[_-]?key|token|password|secret)["']?\s*[:=]\s*["']?))[^"',\s]+"""
)
KEY = re.compile(r"(?i)(authorization|api[_-]?key|token|password|secret)$")
BEARER = re.compile(r"(?i)\bsk-[a-z0-9_-]{12,}")


def redact(value):
    """原始请求和模型结果可能嵌套凭据，递归处理后再构造各个视图。"""
    if isinstance(value, dict):
        return {k: "******" if KEY.search(k) else redact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return BEARER.sub("******", SECRET.sub(r"\g<1>******", value))
    return value


def metadata(stage, event, model, status, ms, raw):
    data = redact(raw)

    def pick(keys):
        return {k: data[k] for k in keys.split() if k in data}

    llm = event == "llm_call"
    kind = (
        event
        if llm
        else next((v for k, v in KINDS.items() if stage.startswith(k)), event)
    )
    data.setdefault("schema_version", VERSION)
    data.setdefault("event_kind", kind)
    summary = dict(stage=stage, event_type=event, status=status, duration_ms=ms)
    if model:
        summary["model"] = model
    summary.update(
        pick(
            "route intent protocol ok message relevance_status relevance_reason reason code result_item_count"
        )
    )
    for key in (
        "product_ids",
        "candidate_product_ids",
        "dropped_product_ids",
        "chunk_ids",
    ):
        if data.get(key):
            summary[key] = data[key]
    data.setdefault("summary", summary)
    for name, keys in {
        "input": "messages temperature prompt_chars prompt_hash"
        if llm
        else "arguments query original_query normalized_query",
        "output": "raw_output filtered_output raw_length streamed final_found"
        if llm
        else "result observation observation_json blocks blocks_json filtered_output raw_output",
        "debug": "used_record_ids referenced_product_ids memory_summary candidate_count attachment_count deterministic result_truncated admin_visible_note",
    }.items():
        if values := pick(keys):
            data.setdefault(name, values)
    return data


def tool_payload(name, args, result, ms, deterministic):
    """追踪完整工具入参及返回值，保持送给模型的 Observation 不变。"""
    payload = result.get("result", {})
    items = payload.get("items") or []
    obs = dict(result, tool=name, duration_ms=ms)
    for key in (
        "candidate_product_ids",
        "dropped_product_ids",
        "relevance_status",
        "relevance_reason",
    ):
        if key in payload:
            obs[key] = payload[key]
    if name == "search_knowledge":
        obs["chunk_ids"] = [p["chunkId"] for p in items]
    if name == "search_image_products":
        timings = payload.get("durations", {})
        obs["result"] = dict(
            payload,
            embedding_ms=timings.get("embedding_ms", 0),
            search_ms=timings.get("vector_search_ms", 0),
        )
    return dict(
        **obs,
        arguments=args,
        observation=obs,
        observation_json=js(redact(result)),
        result_item_count=len(items),
        result_truncated=False,
        deterministic=deterministic,
    )
