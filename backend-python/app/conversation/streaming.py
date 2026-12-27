"""在会话层启动导购任务，将运行时事件汇总为可回放的记录并通过 SSE 推送。"""

import asyncio
import logging
import os
import time

from app.agent import trace as runs
from app.agent.orchestrator import ShopAgent
from app.agent.prompts import prompt_map
from app.conversation import context, long_term
from app.conversation.sessions import preference_records, start
from app.core.settings import cfg
from app.core.telemetry import current_trace
from app.core.values import js
from app.llm import Model
from app.risk import rules as risk
from app.store import memories, receipts
from app.store.mysql import db

# 取消接口通过执行 ID 找到任务。此映射只在当前服务进程内有效。
active = {}


def sse(kind, rid, **data):
    """生成一帧 SSE 事件。

    参数:
        kind: 事件类型，例如 text_delta、message_end 或 error。
        rid: 本次执行记录的 run_id。
        **data: 写入事件 data 字段的额外数据。

    返回:
        可直接作为 HTTP 流内容发送的 SSE 文本帧。
    """
    return (
        "event: " + kind + "\ndata: " + js(dict(type=kind, run_id=rid, **data)) + "\n\n"
    )


async def stream(a, sid, b, model=None):
    """创建或复用执行记录，并返回供 HTTP 层消费的异步事件流。

    启动记录时检查客户端消息 ID。重复请求回放已有内容，首次请求由后台任务生成回答，
    通过队列交给响应迭代器。连接关闭时，迭代器负责取消未完成的生成任务。

    参数:
        a: 当前账号或用户上下文，至少包含 account_id。
        sid: 会话 ID。
        b: 当前请求内容，至少包含 content；可包含 attachments 等附加字段。
        model: 可选的模型实例；未提供时会创建默认 Model 实例。

    返回:
        异步生成器，逐条产生 SSE 文本帧；重复消息只回放已有记录。
    """
    r, hist = await asyncio.to_thread(start, a["account_id"], sid, b)
    rid = r["run_id"]
    model = model or Model()

    async def generate():
        """为本次连接维护事件队列，并逐条产出 SSE 事件。

        返回:
            异步生成器，产出 message_start、状态、文本、分块、追问和
            message_end 等 SSE 文本帧。
        """
        q = asyncio.Queue()
        text = []
        blocks = []
        segments = []
        follow = []

        async def trace(stage, event, meta, ms=0, **details):
            """异步记录一条执行追踪。

            参数:
                stage: 追踪阶段，例如 run 或 memory.summary。
                event: 阶段内的事件名，例如 start、completed 或 failed。
                meta: 与事件相关的附加信息。
                ms: 可选的阶段耗时，单位为毫秒，默认为 0。

            返回:
                无返回值；等待工作线程完成追踪记录后结束。
            """
            try:
                await asyncio.to_thread(
                    runs.write_trace,
                    rid,
                    r["trace_id"],
                    a["account_id"],
                    stage,
                    event,
                    meta,
                    ms,
                    **details,
                )

            except Exception:
                logging.warning("追踪写入失败 run=%s stage=%s", rid, stage)

        async def emit(kind, **data):
            """更新回放数据并将对应事件放入消费队列。

            参数:
                kind: 要发送的事件类型。
                **data: 事件载荷；例如 text_delta 使用 delta，followups 使用 questions。

            返回:
                无返回值；等待 SSE 文本帧入队后结束。
            """
            if kind == "thinking_delta":
                step = data["step"]
                old = next(
                    (
                        x
                        for x in segments
                        if x.get("thought", {}).get("id") == step["id"]
                    ),
                    None,
                )
                if old:
                    old["thought"] = step
                else:
                    segments.append(dict(type="thinking", thought=step))
            if kind == "text_delta":
                x = data["delta"]
                text.append(x)
                if segments and segments[-1]["type"] == "text":
                    segments[-1]["text"] += x
                else:
                    segments.append(dict(type="text", text=x))
            if kind in ("block_delta", "content_delta"):
                part = data.get("block") or data["part"]
                if part["type"] != "text":
                    blocks.append(part)
                    segments.append(dict(type="block", block=part))
            if kind == "followups":
                follow[:] = data["questions"]
            await q.put(sse(kind, rid, **data))

        summary = ""

        async def produce():
            # 绑定到当前任务。并发请求各自持有回调，检索线程通过 to_thread 继承它。
            token = current_trace.set(trace)
            try:
                await process()
            finally:
                current_trace.reset(token)

        async def process():
            """执行风控、导购和结果持久化流程。

            风控拦截、正常完成、异常失败或任务取消都会进入 finally 块，
            保存当前状态和已生成内容，并向消费队列发送结束信号。

            返回:
                无返回值；流程结束后会向事件队列放入 message_end 或结束哨兵。
            """
            nonlocal summary
            status = "completed"
            blocked = None
            error = ""
            ts = time.monotonic()
            try:
                await trace(
                    "run", "start", {"session_id": sid, "message_id": r["message_id"]}
                )
                p = await asyncio.to_thread(prompt_map)
                blocked = risk.check(b["content"]) or risk.check_account(a)
                if blocked:
                    account_block = blocked.get("code") == "risk_account"
                    info = {"code": blocked.get("code", "risk_blocked")}
                    if account_block:
                        info["account_status"] = a.get("status", "")
                    else:
                        info["matched"] = blocked.get("matched", "")
                    await trace(
                        "risk",
                        "blocked_account" if account_block else "blocked",
                        info,
                        status="blocked",
                    )
                    await emit(
                        "block_delta",
                        block=dict(
                            type="warning",
                            message=blocked.get("message", "请求已拦截"),
                            code=blocked.get("code", "risk_blocked"),
                        ),
                    )
                else:

                    def load_preferences():
                        with db() as d:
                            return preference_records(d, a["account_id"], sid)

                    async def load_context(profile):
                        return await context.project(
                            model, a["account_id"], sid, profile
                        )

                    agent = ShopAgent(
                        model,
                        p,
                        dict(a, _run_id=rid),
                        b["content"],
                        b.get("attachments") or [],
                        hist,
                        emit,
                        trace,
                        context_loader=load_context
                        if context.enabled(a["account_id"])
                        else None,
                        preference_loader=load_preferences
                        if os.getenv("SHOP_MEMORY_PREFERENCES") == "1"
                        and not context.enabled(a["account_id"])
                        else None,
                    )
                    keys = (
                        long_term.forget_keys(b["content"])
                        if long_term.allowed(a["account_id"])
                        else set()
                    )
                    if keys:
                        await asyncio.to_thread(
                            memories.forget, a["account_id"], rid, keys
                        )
                        agent.direct_answer = True
                        await agent.output.text(
                            "已清除相应长期偏好，原聊天记录仍保留。"
                        )
                    else:
                        await agent.run()

                    async def summarize():
                        nonlocal summary
                        if not (
                            text
                            and model.enabled
                            and not agent.direct_answer
                            and cfg["memory.summary_enabled"]["config_value"] == "true"
                        ):
                            return
                        try:
                            payload = (
                                "旧摘要："
                                + r["previous_summary"]
                                + chr(10)
                                + "最新用户问题："
                                + b["content"]
                                + chr(10)
                                + "最新助手回答："
                                + "".join(text)[:1800]
                            )
                            result = await asyncio.wait_for(
                                model.structured(
                                    p["session_summary"], payload, "memory_summary"
                                ),
                                10,
                            )
                            summary = result.get("summary", "").strip()[:200]

                        except Exception:
                            logging.warning("Session summary unavailable")

                    # 两项工作都只依赖已完成的正文。统一等待，避免下一轮读到旧摘要，
                    # 或追问在 message_end 之后才发出。取消会传递给两个子任务。
                    if os.getenv("SHOP_PARALLEL_TAIL", "1") == "1":
                        await asyncio.gather(agent.send_followups(), summarize())
                    else:
                        await agent.send_followups()
                        await summarize()
            except asyncio.CancelledError:
                status = "canceled"
            except Exception as e:
                logging.error("agent %s failed: %s", rid, type(e).__name__)
                status = "failed"
                error = type(e).__name__
            finally:
                try:
                    await asyncio.to_thread(
                        runs.finish,
                        rid,
                        sid,
                        r["previous_summary"],
                        status,
                        summary,
                        text,
                        blocks,
                        segments,
                        follow,
                        blocked=bool(blocked),
                    )
                    await trace(
                        "run",
                        status,
                        dict(ok=status == "completed"),
                        int((time.monotonic() - ts) * 1000),
                        status="blocked"
                        if blocked
                        else ("ok" if status == "completed" else status),
                        error=error,
                    )
                    if status != "completed":
                        await emit(
                            "error",
                            code=status,
                            message="已停止生成"
                            if status == "canceled"
                            else "生成失败，请稍后重试",
                        )
                    await emit("message_end")
                    if status == "completed" and not blocked:
                        context.schedule(model, a["account_id"], sid, b["content"])
                finally:
                    # 即使保存结果失败，也要通知消费端退出等待。
                    await q.put(None)

        initial = sse(
            "message_start",
            rid,
            session_id=sid,
            user_message_id=r["message_id"],
            trace_id=r["trace_id"],
        )
        # None 表示重复消息。空列表表示首次请求没有历史记录，仍需执行 Agent。
        if hist is None:
            yield initial
            replay = r
            if r["status"] in {"failed", "canceled"} or "暂不能确认" in (
                r.get("content") or ""
            ):
                try:
                    replay = (
                        await asyncio.to_thread(
                            receipts.committed_cart, a["account_id"], rid
                        )
                        or r
                    )
                except Exception as exc:
                    logging.warning(
                        "receipt replay unavailable: %s", type(exc).__name__
                    )
            yield sse(
                "status", rid, stage="duplicate_message", text="已返回已有执行记录"
            )
            if replay.get("content"):
                yield sse("text_delta", rid, delta=replay["content"])
            for block in replay.get("blocks", []):
                yield sse("block_delta", rid, block=block)
            if r.get("followups"):
                yield sse("followups", rid, questions=r["followups"])
            yield sse("message_end", rid)
            return
        task = asyncio.create_task(produce())
        # 任务可能在首次调度前就被取消，此时 produce 的 finally 不会运行。
        task.add_done_callback(lambda _: q.put_nowait(None))
        active[rid] = task
        try:
            await asyncio.sleep(0)
            yield initial
            while True:
                item = await q.get()
                if item is None:
                    break
                yield item
        finally:
            active.pop(rid, None)
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    return generate()
