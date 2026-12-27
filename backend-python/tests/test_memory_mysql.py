"""隔离 MySQL 专项。每个测试注册独立账号，绝不清空已有表。"""

import asyncio
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.agent.trace import finish
from app.conversation import long_term
from app.conversation.sessions import sessions, start
from app.conversation.streaming import stream
from app.core.values import uid
from app.store import memories
from app.store.mysql import db

pytestmark = pytest.mark.skipif(
    os.getenv("SHOP_MEMORY_MYSQL_TEST") != "1", reason="requires isolated MySQL"
)


class Model:
    enabled = True
    calls = 0

    async def structured(self, prompt, payload, role):
        self.calls += 1
        data = json.loads(payload)
        if isinstance(data, dict):
            return {"indices": [0]}
        text = data[0]["text"]
        return {
            "changes": [
                {"key": key, "op": "set", "value": v, "source": 0}
                for key, v in [
                    ("鞋码", "42码"),
                    ("鞋子尺码", "43码"),
                    ("颜色偏好", "蓝色"),
                ]
                if v in text
            ]
        }


def create():
    aid = uid("bench")
    with db() as d:
        d.insert(
            "accounts",
            account_id=aid,
            username=aid,
            password_hash="!",
            display_name="记忆验证",
            role="user",
        )
    return aid


def new(aid):
    return sessions(aid, "", "POST", {}, {})["session_id"]


@pytest.fixture
def user(monkeypatch):
    if (
        os.getenv("SHOP_DB") != "xzxg_bench_v1"
        or os.getenv("SHOP_PORT_DB", "13306") != "13306"
    ):
        pytest.fail("只允许隔离评测库")
    memories.migrate()
    aid = create()
    for k in ["PERSIST", "CROSS_SESSION", "READBACK"]:
        monkeypatch.setenv("SHOP_MEMORY_" + k, "1")
    monkeypatch.setenv("SHOP_MEMORY_ACCOUNTS", aid)
    return aid, new(aid)


def add(user, text="我平时穿42码", status="completed"):
    aid, sid = user
    r, _ = start(aid, sid, dict(content=text))
    finish(r["run_id"], sid, "", status, "", ["好"], [], [], [])
    return r["run_id"]


def process(user, model=None):
    return asyncio.run(long_term.process_one(model or Model(), user[0]))


def query(user, q):
    async def ask():
        frames = await stream(
            dict(account_id=user[0], role="user", status="active"),
            user[1],
            dict(content=q),
            Model(),
        )
        data = [json.loads(f.split("data: ", 1)[1]) async for f in frames]
        assert not any(e["type"] == "error" for e in data)
        return "".join(e["delta"] for e in data if e["type"] == "text_delta")

    return asyncio.run(ask())


def test_restart_and_distance(user):
    aid, sid = user
    rid = add(user)
    assert process(user)
    with db() as d:
        d.run(
            "update agent_runs set created_at=date_sub(now(),interval 60 day) where run_id=%s",
            rid,
        )
    for _ in range(51):
        add(user, "还有吗？")
    assert "42码" in query((aid, new(aid)), "我平时穿几码？")
    code = "from app.conversation import context;import asyncio,sys;print(asyncio.run(context.project(type('M',(),{'enabled':False})(),sys.argv[1],'new',True))[0]['鞋码'])"
    assert (
        subprocess.check_output([sys.executable, "-X", "utf8", "-c", code, aid])
        .decode()
        .strip()
        == "42码"
    )


def test_update_duplicate(user):
    aid, sid = user
    add(user)
    m = Model()
    assert process(user, m)
    rid = add(user, "更正，我现在穿43码")
    assert process(user, m)
    assert not process(user, m)
    assert m.calls == 2 and memories.load(aid) == {"鞋码": "43码"}
    with db() as d:
        row = d.one("select * from user_memories where account_id=%s", aid)
        assert row["source_run_id"] == rid and "43码" in row["evidence"]


def test_concurrent(user):
    aid, _ = user
    add(user)
    add(user, "我穿43码")
    with ThreadPoolExecutor(2) as pool:
        jobs = list(pool.map(memories.claim, [aid, aid]))
    assert all(jobs) and jobs[0]["seq"] != jobs[1]["seq"]
    for j in sorted(jobs, key=lambda j: -j["seq"]):
        memories.commit(j, {"鞋码": ("鞋靴", j["content"][-3:])})
    assert memories.load(aid) == {"鞋码": "43码"}


def test_delayed_forget(user):
    aid, sid = user
    add(user, "我穿42码，喜欢蓝色")
    process(user)
    add(user, "我穿43码")
    late = memories.claim(aid)
    assert "清除" in query(user, "请忘掉我的鞋码")
    memories.commit(late, {"鞋码": ("鞋靴", "43码")})
    assert memories.load(aid) == {"颜色偏好": "蓝色"}
    with db() as d:
        assert d.one(
            "select value,evidence from user_memories where account_id=%s and attribute='鞋码'",
            aid,
        ) == dict(value=None, evidence=None)
    add(user)
    process(user)
    assert memories.load(aid)["鞋码"] == "42码"
    assert "清除" in query(user, "删除所有记忆")
    assert not memories.load(aid)


def test_remove_source(user):
    aid, sid = user
    add(user)
    process(user)
    add(user, "我穿43码")
    job = memories.claim(aid)
    sessions(aid, sid, "DELETE", {}, {})
    memories.commit(job, {"鞋码": ("鞋靴", "43码")})
    assert not memories.load(aid)


def test_isolation(user, monkeypatch):
    aid, _ = user
    add(user)
    process(user)
    other = create()
    assert not memories.load(other)
    monkeypatch.setenv("SHOP_MEMORY_ACCOUNTS", other)
    assert asyncio.run(long_term.read(Model(), aid)) == ({}, "empty")
    assert "42码" not in query((other, new(other)), "我平时穿几码？")


def test_failure_recovery(user):
    aid, _ = user
    add(user)

    class Bad(Model):
        async def structured(self, *a):
            raise TimeoutError()

    process(user, Bad())
    with db() as d:
        d.run("update memory_jobs set ready_at=now() where account_id=%s", aid)
    stale = memories.claim(aid)
    with db() as d:
        d.run("update memory_jobs set ready_at=now() where account_id=%s", aid)
    assert process(user)
    memories.commit(stale, {"鞋码": ("鞋靴", "99码")})
    assert memories.load(aid) == {"鞋码": "42码"}


def test_noop(user):
    for text in [
        "这次给我爸买42码",
        "我穿42码，别记住",
        "如果穿42码怎么办？",
        "我的验证码是42码",
    ]:
        add(user, text)
    add(user, status="failed")
    assert not process(user)


def test_expired(user):
    add(user)
    process(user)
    with db() as d:
        d.run(
            "update user_memories set expires_at=date_sub(now(),interval 1 day) where account_id=%s",
            user[0],
        )
    assert not memories.load(user[0])


@pytest.mark.skipif(os.getenv("SHOP_MEMORY_LIVE") != "1", reason="paid provider")
def test_qwen(user):
    from scripts.bench.run import Meter

    m = Meter()
    assert m.enabled and m.name == "qwen3.8-flash" and m.provider == "dmxapi"
    for t, v in [("我平时买鞋穿42码", "42"), ("更正一下，我现在的鞋码是43码", "43")]:
        add(user, t)
        assert process(user, m)
        assert v in memories.load(user[0])["鞋码"]
    print("receipts", [r.get("cost") for r in m.usage])


def test_blocked_and_running(user):
    aid, sid = user
    r, _ = start(aid, sid, dict(content="我平时穿42码"))
    assert not process(user)
    finish(r["run_id"], sid, "", "completed", "", [], [], [], [], blocked=True)
    assert not process(user)
    assert not memories.load(aid)


def test_pending_correction(user):
    aid, _ = user
    add(user)
    process(user)
    add(user, "我现在穿43码")
    job = memories.claim(aid)
    assert asyncio.run(long_term.read(Model(), aid)) == ({}, "unavailable")
    memories.commit(job, {"鞋码": ("鞋靴", "43码")})
    assert asyncio.run(long_term.read(Model(), aid)) == ({"鞋码": "43码"}, "mysql")


def test_late_new_attribute_after_forget_all(user):
    add(user, "我喜欢蓝色")
    job = memories.claim(user[0])
    assert "清除" in query(user, "清空记忆")
    memories.commit(job, {"颜色偏好": ("通用", "蓝色")})
    assert not memories.load(user[0])


def test_worker_resume_and_duplicate(user, monkeypatch):
    """同一消息重放不创建第二个任务，新 worker 可接手已提交任务。"""
    aid, sid = user
    payload = dict(content="我平时穿42码", client_message_id=uid("client"))
    run, _ = start(aid, sid, payload)
    finish(run["run_id"], sid, "", "completed", "", ["好"], [], [], [])
    duplicate, hist = start(aid, sid, payload)
    assert hist is None and run["run_id"] == duplicate["run_id"]
    m = Model()
    monkeypatch.setattr("app.llm.Model", lambda: m)

    async def check():
        task = asyncio.create_task(long_term.worker())
        try:
            for _ in range(100):
                if await asyncio.to_thread(memories.load, aid):
                    return
                await asyncio.sleep(0.05)
            pytest.fail("worker did not commit")
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(check())
    assert m.calls == 1 and not process(user, m)
    with db() as d:
        assert (
            d.one("select count(*) n from memory_jobs where account_id=%s", aid)["n"]
            == 1
        )
