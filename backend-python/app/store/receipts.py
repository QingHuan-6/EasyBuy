"""交易回执。业务变更和结果快照共用事务，重连只能读回执，不能重放写操作。"""

import json
import os
from functools import lru_cache

from app.core.values import js, sha
from app.store.mysql import db


@lru_cache(maxsize=8)
def _ensure(database, port):
    # DDL 使用独立连接，不能放进商品写事务，否则 MySQL 会隐式提交。
    with db() as d:
        d.run("""create table if not exists agent_write_receipts(
            account_id varchar(64) not null,run_id varchar(64) not null,
            operation_id char(64) not null, tool varchar(64) not null,
            fingerprint char(64) not null, result_json json not null,
            created_at datetime(6) not null default current_timestamp(6),
            primary key(account_id,run_id,operation_id)
        ) engine=InnoDB default charset=utf8mb4""")


def ensure():
    _ensure(
        os.getenv("SHOP_DB", "xzxg_python_test"), os.getenv("SHOP_PORT_DB", "13306")
    )


def identity(account, name, args):
    # 同一请求内，修改与删除共享条目级排他键。加购允许不同商品分别提交。
    target = next(
        (
            args[k]
            for k in (
                "cart_item_id",
                "product_id",
                "order_item_id",
                "order_id",
                "coupon_id",
            )
            if k in args
        ),
        "",
    )
    scope = "cart_line" if name in ("update_cart_item", "delete_cart_item") else name
    return (
        account["account_id"],
        account["_run_id"],
        sha(js([scope, target])),
        sha(json.dumps([name, args], sort_keys=True, ensure_ascii=False)),
    )


def lookup(d, key):
    row = d.one(
        """select fingerprint,result_json from agent_write_receipts
        where account_id=%s and run_id=%s and operation_id=%s""",
        *key[:3],
    )
    if row:
        if row["fingerprint"] != key[3]:
            raise ValueError("该目标本轮已有不同操作，请核对后重新发起。")
        return json.loads(row["result_json"])


def recover(account, name, args):
    with db() as d:
        return lookup(d, identity(account, name, args))


def committed_cart(aid, rid):
    """上次连接中断后，只读本次请求最后已提交的购物车快照。"""
    ensure()
    with db() as d:
        rows = d.all(
            """select tool,result_json from agent_write_receipts
            where account_id=%s and run_id=%s order by created_at""",
            aid,
            rid,
        )
    labels = {
        "add_cart_item": "加购",
        "update_cart_item": "更新购物车",
        "delete_cart_item": "删除购物车商品",
    }
    if not rows or any(row["tool"] not in labels for row in rows):
        return None
    return dict(
        content="已核实本次提交的操作："
        + "、".join(labels[row["tool"]] for row in rows)
        + "。请核对操作后的购物车记录。",
        blocks=[dict(type="cart_state", cart=json.loads(rows[-1]["result_json"]))],
    )


def execute(account, name, args, handler):
    ensure()
    key = identity(account, name, args)
    with db() as d:
        # 串行化同一 run 的并发重入，锁内只做本地数据库操作。
        run = d.one(
            "select status from agent_runs where run_id=%s and account_id=%s for update",
            key[1],
            key[0],
        )
        saved = lookup(d, key)
        if saved is not None:
            return saved
        if not run or run["status"] != "running":
            raise ValueError("请求已结束，未执行操作。")
        result = handler(d, key[0], args)
        d.insert(
            "agent_write_receipts",
            account_id=key[0],
            run_id=key[1],
            operation_id=key[2],
            fingerprint=key[3],
            tool=name,
            result_json=js(result),
        )
        return result
