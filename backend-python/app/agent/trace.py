"""记录 Agent 各阶段事件，并保存一次执行的最终结果。"""

import os
from datetime import datetime

from app.core.values import js, uid
from app.store import memories
from app.store.mysql import db

from .trace_schema import metadata, redact


def write_trace(
    rid,
    trace_id,
    account_id,
    stage,
    event,
    meta,
    ms,
    *,
    model="",
    status=None,
    error="",
):
    """为一次阶段事件生成独立 ID，通过 run_id 和 trace_id 关联同一次执行，耗时单位为毫秒。"""
    status = status or ("ok" if meta.get("ok", True) else "failed")
    payload = metadata(stage, event, model, status, ms, meta)
    with db() as d:
        d.insert(
            "agent_trace_events",
            trace_event_id=uid("trc"),
            run_id=rid,
            trace_id=trace_id,
            account_id=account_id,
            stage=stage,
            event_type=event,
            status=status,
            model=model,
            error=redact(error),
            duration_ms=ms,
            metadata_json=js(payload),
            created_at=datetime.now(),
        )


def finish(
    rid,
    sid,
    previous_summary,
    status,
    summary,
    text,
    blocks,
    segments,
    follow,
    *,
    blocked=False,
):
    """保存正文、内容块、展示顺序和追问。仅在执行成功且生成了摘要时尝试更新会话。"""
    with db() as d:
        # 只更新 running 状态的记录，避免覆盖取消接口已写入的终态。
        changed = d.run(
            """update agent_runs set status=%s,content=%s,blocks_json=%s,segments_json=%s,followups_json=%s,updated_at=now()
         where run_id=%s and status='running'""",
            status,
            "".join(text),
            js(blocks),
            js(segments),
            js(follow),
            rid,
        )
        if os.getenv("SHOP_MEMORY_PERSIST") == "1":
            memories.finalize(
                d, rid, bool(changed and status == "completed" and not blocked)
            )
        # 以请求开始时的摘要作为更新条件，避免较慢的请求覆盖并发写入的新摘要。
        if status == "completed" and summary:
            d.run(
                "update chat_sessions set summary=%s,updated_at=now() where session_id=%s and summary=%s",
                summary,
                sid,
                previous_summary,
            )
