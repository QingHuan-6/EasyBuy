import json
import os
import re
from datetime import datetime

from app.conversation import long_term
from app.core.errors import fail, require
from app.core.settings import cfg
from app.core.values import js, page, public, uid
from app.store import memories
from app.store.mysql import db


def session(d, aid, sid, lock=False):
    return require(
        d.one(
            "select * from chat_sessions where account_id=%s and session_id=%s and deleted_at is null"
            + (" for update" if lock else ""),
            aid,
            sid,
        ),
        "session_not_found",
        "会话不存在",
    )


def sessions(aid, path, method, b, q):
    with db() as d:
        if not path and method == "POST":
            sid = uid("sess")
            d.insert(
                "chat_sessions",
                session_id=sid,
                account_id=aid,
                title=(b.get("title") or "AI 导购")[:128],
                summary="",
                created_at=datetime.now(),
            )
            return public(session(d, aid, sid))
        if method == "GET" and path in ("", "search"):
            keyword = "%" + str(q.get("q", "")) + "%"
            rows = d.all(
                """select s.* from chat_sessions s where account_id=%s and deleted_at is null
                and (title like %s or summary like %s or exists(select 1 from user_messages u where u.session_id=s.session_id and u.content like %s))
                order by pinned_at desc,updated_at desc,session_id desc""",
                aid,
                keyword,
                keyword,
                keyword,
            )
            return page(list(map(public, rows)), q)
        sid, _, action = path.partition(":")
        row = session(d, aid, sid, True)
        if method == "GET":
            msgs = []
            for m in d.all(
                "select * from user_messages where account_id=%s and session_id=%s order by created_at,message_id",
                aid,
                sid,
            ):
                runs = d.all(
                    "select * from agent_runs where account_id=%s and message_id=%s",
                    aid,
                    m["message_id"],
                )
                msgs.append(dict(public(m), runs=list(map(public, runs))))
            return dict(session=public(row), messages=msgs)
        if method == "DELETE":
            if long_term.configured():
                memories.remove_session(d, aid, sid)
            d.run("update chat_sessions set deleted_at=now() where session_id=%s", sid)
            return dict(session_id=sid, status="deleted")
        if method == "PATCH":
            fields = {k: b[k] for k in ["title", "summary"] if k in b}
        elif action == "pin":
            fields = {"pinned_at": datetime.now() if b.get("pinned") else None}
        elif action == "summarize":
            hist = history(d, aid, sid)
            fields = dict(
                title=hist[-1]["user_query"][:24] if hist else row["title"],
                summary=" ".join(x["user_query"] for x in reversed(hist))[:400],
            )
        else:
            fail()
        d.update("chat_sessions", "session_id=%s", [sid], fields)
        return public(session(d, aid, sid))


def history(d, aid, sid):
    if cfg["memory.enabled"]["config_value"] != "true":
        return []
    hours = int(cfg["memory.window_hours"]["config_value"])
    turns = int(cfg["memory.window_turns"]["config_value"])
    chars = int(cfg["memory.max_turn_chars"]["config_value"])
    rows = d.all(
        """select r.run_id record_id,m.content user_query,r.content final_answer,r.blocks_json
    from agent_runs r join user_messages m using(message_id) where r.account_id=%s and r.session_id=%s and r.status='completed' and r.created_at>=date_sub(now(),interval %s hour) order by r.created_at desc,r.run_id desc limit %s""",
        aid,
        sid,
        hours if hours > 0 else 24,
        turns if turns > 0 else 5,
    )
    if rows and os.getenv("SHOP_ROUTING") == "cases":
        # 仅上一成功轮的边界可截断更早记录。没有该事件时保留原记忆窗口。
        boundary = d.one(
            """select metadata_json from agent_trace_events
            where account_id=%s and run_id=%s and stage='planner.cases'
            and event_type='context' limit 1""",
            aid,
            rows[0]["record_id"],
        )
        if boundary:
            meta = boundary["metadata_json"]
            keep = (json.loads(meta) if isinstance(meta, str) else meta).get("keep")
            if type(keep) is int and 0 <= keep <= 3:
                rows = rows[: keep + 1]
    for x in rows:
        ids = []
        for block in json.loads(x.pop("blocks_json") or "[]"):
            if block.get("product"):
                ids.append(block["product"]["productId"])
            ids.extend(block.get("product_ids", []))
        x["product_ids"] = list(dict.fromkeys(ids))
        x["final_answer"] = (x["final_answer"] or "")[: chars if chars > 0 else 1200]
    return rows


def preference_records(d, aid, sid):
    """仅在用户回问本人偏好时查询。跨会话另行开启，不读取已删除会话和工具结果。"""
    if cfg["memory.enabled"]["config_value"] != "true":
        return []
    cross = os.getenv("SHOP_MEMORY_CROSS_SESSION") == "1"
    scope = "" if cross else " and r.session_id=%s"
    args = (aid, 720) if cross else (aid, 24, sid)
    rows = d.all(
        """select r.run_id record_id,m.content user_query
        from agent_runs r join user_messages m using(message_id)
        join chat_sessions s on s.session_id=r.session_id and s.account_id=r.account_id
        where r.account_id=%s and s.deleted_at is null and r.status='completed'
        and r.created_at>=date_sub(now(),interval %s hour)"""
        + scope
        + " order by r.created_at desc,r.run_id desc limit 30",
        *args,
    )
    # 只保留有限的本人陈述，不把历次工具调用或完整商品卡送入模型。
    seen = set()
    result = []
    for row in rows:
        text = row["user_query"].strip()
        if (
            not text
            or text in seen
            or len(text) > 160
            or not re.search("我|平时|习惯|喜欢|偏好|尺码|码|预算", text)
            or re.search(r"[?？]|\d{7,}|https?://|sk-|密码|验证码|地址|身份证", text)
        ):
            continue
        seen.add(text)
        result.append(row)
    return result


def start(aid, sid, b):
    text = require(
        b.get("content", "").strip(), "empty_content", "消息内容不能为空", 400
    )
    client = b.get("client_message_id") or uid("client")
    with db() as d:
        current = session(d, aid, sid, True)
        old = d.one(
            """select r.*,m.content request_text,m.attachments_json request_files from agent_runs r join user_messages m using(message_id)
            where r.account_id=%s and r.session_id=%s and m.client_message_id=%s""",
            aid,
            sid,
            client,
        )
        if old:
            if old.pop("request_text") != text or json.loads(
                old.pop("request_files") or "[]"
            ) != json.loads(js(b.get("attachments") or [])):
                fail("message_conflict", "该消息编号已用于其他内容，请重新发起。", 409)
            return public(old), None
        now = datetime.now()
        mid = uid("msg")
        hist = history(d, aid, sid)
        d.insert(
            "user_messages",
            message_id=mid,
            session_id=sid,
            account_id=aid,
            client_message_id=client,
            content=text,
            attachments_json=js(b.get("attachments") or []),
            created_at=now,
        )
        r = dict(
            run_id=uid("run"),
            session_id=sid,
            account_id=aid,
            message_id=mid,
            status="running",
            trace_id=uid("trace"),
            created_at=now,
            updated_at=now,
        )
        d.insert("agent_runs", **r)
        long_term.enqueue(d, aid, sid, r["run_id"], text)
        d.run(
            """update chat_sessions set title=if(title='AI 导购',%s,title),message_count=message_count+1,last_message_at=now(),updated_at=now() where session_id=%s""",
            text[:24],
            sid,
        )
        return dict(public(r), previous_summary=current["summary"] or ""), hist


def trace_rows(d, aid, rid):
    if aid:
        require(
            d.one(
                "select run_id from agent_runs where run_id=%s and account_id=%s",
                rid,
                aid,
            )
        )
    return dict(
        items=list(
            map(
                public,
                d.all(
                    "select * from agent_trace_events where run_id=%s order by created_at,trace_event_id",
                    rid,
                ),
            )
        )
    )


def cancel(aid, rid):
    with db() as d:
        row = require(
            d.one(
                "select status from agent_runs where run_id=%s and account_id=%s for update",
                rid,
                aid,
            )
        )
        if row["status"] == "running":
            d.run(
                "update agent_runs set status='canceled',updated_at=now() where run_id=%s",
                rid,
            )
            row["status"] = "canceled"
    return dict(run_id=rid, **row)
