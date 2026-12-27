"""合成历史只用来测信息可见性，不把可见性当作模型正确率。"""

import json
import os
import sqlite3
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from app.agent.memory import resolve_ids
from app.conversation.sessions import history
from app.core.values import js

HERE = Path(__file__).parent


def cases():
    for gap in (1, 5, 10, 20, 30):
        yield dict(
            kind="distance",
            history=["我穿42码宽楦跑鞋"] + ["再看一下别的配色"] * (gap - 1),
            query="我之前说过自己穿多大码？",
            need=["42码"],
        )
    for q, expected in [
        ("把第二款加入购物车", ["p_b"]),
        ("第一款和第三款加入购物车", ["p_a", "p_c"]),
        ("不要第一款，第二款加入购物车", ["p_b"]),
        ("第四款加入购物车", []),
        ("第12款加入购物车", []),
    ]:
        yield dict(
            kind="reference",
            history=["推荐三双跑鞋"],
            cards=["p_a", "p_b", "p_c"],
            query=q,
            ids=expected,
        )
    for category, cap, feature in [
        ("耳机", 500, "降噪"),
        ("跑鞋", 600, "宽楦"),
        ("咖啡", 100, "无糖"),
        ("笔记本", 6000, "16G"),
        ("平板", 3000, "手写"),
    ]:
        yield dict(
            kind="accumulate",
            history=["推荐" + category, f"最多{cap}元", "还要" + feature],
            query="还有别的吗",
            need=[category, str(cap), feature],
        )
        yield dict(
            kind="update",
            history=[
                f"想买{category}，最多{cap}元",
                "希望有" + feature,
                f"预算改成{cap * 2}元",
            ],
            query="照刚才的条件再看看",
            need=[category, str(cap * 2), feature],
            obsolete=f"最多{cap}元",
        )
    for pref, q, fact in [
        ("我的鞋码是42码", "我的鞋码是多少", "42码"),
        ("我喜欢黑色", "我喜欢什么颜色", "黑色"),
        ("我通常喝无糖咖啡", "我喝咖啡加糖吗", "无糖"),
        ("我习惯左手用鼠标", "我惯用哪只手操作鼠标", "左手"),
        ("我经常越野跑", "我平时参加什么运动", "越野跑"),
    ]:
        yield dict(
            kind="cross_session",
            history=[pref],
            query=q,
            need=[fact],
            previous_session=True,
        )
    for h, q, new, old in [
        (["我穿42码", "给我爸爸买44码的鞋"], "我自己穿几码", "42码", "44码"),
        (["我喜欢蓝色", "以后我更喜欢绿色"], "现在我最喜欢什么颜色", "绿色", "蓝色"),
        (["平时预算500元", "这次送人放宽到800元"], "我平时预算多少", "500元", "800元"),
        (["我穿M码", "刚才说错了，我穿L码"], "我应该选什么码", "L码", "M码"),
        (["我的手机是小米", "朋友想买华为"], "我的手机是什么牌子", "小米", "华为"),
    ]:
        yield dict(kind="conflict", history=h, query=q, need=[new], obsolete=old)


class Store:
    """仅转换 MySQL 时间函数和参数占位符，保留生产查询的账号、会话、状态及窗口条件。"""

    def __init__(self, c):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        create table agent_runs(run_id,account_id,session_id,message_id,status,created_at,content,blocks_json);
        create table user_messages(message_id,content);
        create table chat_sessions(session_id,account_id,deleted_at);
        insert into chat_sessions values('s','a',null),('old','a',null),('other','a',1),('s','other',null);
        create table agent_trace_events(account_id,run_id,stage,event_type,metadata_json);
        """)
        for i, text in enumerate(c["history"]):
            self.add(
                i,
                text,
                "a",
                "old" if c.get("previous_session") else "s",
                c.get("cards", []),
            )
        self.add(90, "隔离标记", "other", "s", [])
        self.add(91, "隔离标记", "a", "other", [])

    def add(self, i, q, aid, sid, cards):
        self.conn.execute("insert into user_messages values(?,?)", (i, q))
        self.conn.execute(
            "insert into agent_runs values(?,?,?,?,?,?,?,?)",
            (
                str(i),
                aid,
                sid,
                i,
                "completed",
                i,
                "好的",
                js([dict(product_ids=cards)]),
            ),
        )

    def all(self, sql, *args):
        sql = sql.replace(
            "date_sub(now(),interval %s hour)", "(100 - ? * 3600)"
        ).replace("%s", "?")
        return [dict(r) for r in self.conn.execute(sql, args)]

    def one(self, sql, *args):
        return next(iter(self.all(sql, *args)), None)


def probe(c):
    db = Store(c)
    try:
        rows = history(db, "a", "s")
    finally:
        db.conn.close()
    raw = js(rows)
    assert "隔离标记" not in raw
    if "ids" in c:
        ids = resolve_ids(c["query"], rows)
        return dict(actual=ids, passed=ids == c["ids"])
    return dict(
        visible=all(s in raw for s in c["need"]),
        competing=c.get("obsolete", "!") in raw,
        turns=len(rows),
        chars=len(raw),
    )


def run():
    data = [dict(id=f"mem-{i:02}", **c) for i, c in enumerate(cases(), 1)]
    assert Counter(c["kind"] for c in data) == dict.fromkeys(
        ["reference", "distance", "cross_session", "conflict", "accumulate", "update"],
        5,
    )
    with patch.dict(os.environ, SHOP_ROUTING="cases"):
        for c in data:
            print(c["id"], c["kind"], probe(c))
    (HERE / "cases.jsonl").write_text(
        "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in data), encoding="utf8"
    )


if __name__ == "__main__":
    run()
