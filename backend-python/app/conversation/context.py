"""实验性记忆投影。MySQL 保存原文，按账号显式启用，进程缓存只做加速。"""

import asyncio
import contextvars
import hashlib
import logging
import os
from collections import OrderedDict
from time import monotonic

from app.agent.memory.state import REVOKE, eligible, extract, readback_kind, values
from app.conversation import long_term
from app.core.settings import cfg
from app.core.values import js
from app.store.mysql import db

_cache = OrderedDict()
_pending = {}
MAX_CACHE = 128


def enabled(aid):
    return bool(
        aid
        and cfg["memory.enabled"]["config_value"] == "true"
        and aid in os.getenv("SHOP_MEMORY_ACCOUNTS", "").split(",")
    )


def records(aid, sid, profile):
    """账号、会话和删除状态必须在查缓存前重新检查，防止跨账号复用。"""
    if not enabled(aid) or (profile and os.getenv("SHOP_MEMORY_CROSS_SESSION") != "1"):
        return []
    scope = "" if profile else " and r.session_id=%s"
    args = (aid, 720) if profile else (aid, 24, sid)
    with db() as d:
        rows = d.all(
            """select r.run_id record_id,m.content user_query from agent_runs r
        join user_messages m on r.message_id=m.message_id and r.account_id=m.account_id
        join chat_sessions s on s.session_id=r.session_id and s.account_id=r.account_id
        where r.account_id=%s and r.status='completed' and s.deleted_at is null
        and r.created_at>=date_sub(now(),interval %s hour)"""
            + scope
            + " order by m.created_at desc,r.run_id desc limit 30",
            *args,
        )
    result = eligible(rows[::-1])
    # 回问没有提供新事实，避免用户每问一次都使预热快照失效。
    return (
        [r for r in result if not readback_kind(r["user_query"])] if profile else result
    )


async def project(model, aid, sid, profile):
    """快照版本取自完整来源，迟到的任务不能覆盖新版本。相同版本共享提取任务。"""
    if profile and long_term.configured():
        return await long_term.read(model, aid)
    rows = await asyncio.to_thread(records, aid, sid, profile)
    if not rows:
        return {}, "empty"
    if not profile and os.getenv("SHOP_MEMORY_TASK", "wide") == "wide":
        return [r["user_query"] for r in rows[-12:]], "wide"
    key = (
        aid,
        None if profile else sid,
        profile,
        hashlib.sha256(js(rows).encode()).digest(),
    )
    if key in _cache:
        expiry, data = _cache[key]
        if expiry > monotonic():
            _cache.move_to_end(key)
            return data, "hit"
        del _cache[key]

    async def build():
        try:
            data = values(await extract(model, rows, profile))
            if rows != await asyncio.to_thread(records, aid, sid, profile):
                return {}, "stale"
            _cache[key] = (monotonic() + 900, data)
            if len(_cache) > MAX_CACHE:
                _cache.popitem(last=False)
            return data, "built"
        finally:
            _pending.pop(key, None)

    if key not in _pending:
        _pending[key] = contextvars.Context().run(asyncio.create_task, build())
        _pending[key].add_done_callback(
            lambda t: None if t.cancelled() else t.exception()
        )
    return await asyncio.shield(_pending[key])


_jobs = set()


def schedule(model, aid, sid, text):
    """非阻塞预热。漏跑时读路径从数据库重建，禁止后台写入交易状态。"""
    if long_term.configured() or not enabled(aid) or not model.enabled:
        return
    if REVOKE.search(text):
        for k in list(_cache):
            if k[0] == aid:
                del _cache[k]
        return
    if (
        os.getenv("SHOP_MEMORY_PREWARM") != "1"
        or len(_jobs) >= 4
        or "?" in text
        or "？" in text
        or readback_kind(text)
    ):
        return

    async def run():
        try:
            await project(model, aid, sid, True)
        except Exception as exc:
            logging.warning("memory prewarm failed: %s", type(exc).__name__)

    task = contextvars.Context().run(asyncio.create_task, run())
    _jobs.add(task)
    task.add_done_callback(_jobs.discard)
    return task
