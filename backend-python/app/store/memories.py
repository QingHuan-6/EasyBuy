"""MySQL 记忆仓库。任务序号在消息入库时分配，不按模型完成顺序决定新旧。"""

from app.core.values import uid
from app.store.mysql import db


def migrate():
    with db() as d:
        d.run("""create table if not exists memory_jobs(
            seq bigint unsigned auto_increment primary key,
            account_id varchar(64) not null, session_id varchar(64) not null,
            run_id varchar(64) not null unique,
            state varchar(16) not null default 'pending',
            attempts int not null default 0, lease varchar(64),
            ready_at datetime(6) not null default current_timestamp(6),
            index(state,ready_at), index(account_id,state,seq), index(session_id)
        ) engine=InnoDB default charset=utf8mb4""")
        d.run("""create table if not exists user_memories(
            memory_id varchar(64) primary key,account_id varchar(64) not null,
            subject varchar(16) not null default 'self',category varchar(32) not null,
            attribute varchar(32) not null, value varchar(64), evidence varchar(160),
            source_run_id varchar(64) not null, source_session_id varchar(64) not null,
            version bigint unsigned not null,status varchar(16) not null,
            created_at datetime(6) default current_timestamp(6),
            updated_at datetime(6) default current_timestamp(6) on update current_timestamp(6),
            expires_at datetime(6) null,
            unique key fact(account_id,subject,attribute), index(source_session_id)
        ) engine=InnoDB default charset=utf8mb4""")


def enqueue(d, aid, sid, rid):
    d.insert("memory_jobs", account_id=aid, session_id=sid, run_id=rid, state="waiting")


def finalize(d, rid, approved):
    # 与回答终态一起提交。被风控拦截的回答也可能标记 completed。
    d.run(
        """update memory_jobs set state=%s where run_id=%s and state='waiting'""",
        "pending" if approved else "skipped",
        rid,
    )


def pending(aid):
    """有更正正在处理时不把旧事实当成最新答案。"""
    with db() as d:
        return bool(
            d.one(
                """select j.seq from memory_jobs j
            join agent_runs r on r.run_id=j.run_id and r.account_id=j.account_id
            where j.account_id=%s and j.state='pending' and r.status='completed' limit 1""",
                aid,
            )
        )


def claim(aid):
    """短事务抢占一个已完成对话，崩溃后租约到期可重试。"""
    with db() as d:
        row = d.one(
            """select j.seq,j.run_id,j.session_id,j.account_id,j.attempts,m.content
            from memory_jobs j join agent_runs r on r.run_id=j.run_id and r.account_id=j.account_id
            join user_messages m on m.message_id=r.message_id and m.account_id=r.account_id
            join chat_sessions s on s.session_id=j.session_id and s.account_id=j.account_id
            where j.account_id=%s and j.state='pending' and j.ready_at<=now(6)
            and s.deleted_at is null and r.status='completed'
            order by j.seq limit 1 for update of j skip locked""",
            aid,
        )
        if not row:
            return None
        row["lease"] = uid("lease")
        d.run(
            """update memory_jobs set lease=%s,attempts=attempts+1,
            ready_at=date_add(now(6),interval 120 second) where seq=%s""",
            row["lease"],
            row["seq"],
        )
        return row


def retry(job):
    with db() as d:
        d.run(
            """update memory_jobs set lease=null,state=if(attempts>=4,'failed','pending'),
            ready_at=date_add(now(6),interval 5 second) where seq=%s and lease=%s""",
            job["seq"],
            job["lease"],
        )


def _put(d, job, key, category, value):
    # 账号锁串行化同一用户的并发更新。空值标记只保留版本屏障。
    aid = job["account_id"]
    old = d.one(
        "select version from user_memories where account_id=%s and attribute=%s for update",
        aid,
        key,
    )
    if old and old["version"] >= job["seq"]:
        return
    # 仅存已核对的原文片段，整句可能同时包含其他已撤回属性。
    fields = dict(
        category=category,
        value=value,
        evidence=value,
        source_run_id=job["run_id"],
        source_session_id=job["session_id"],
        version=job["seq"],
        status="active" if value else "deleted",
        expires_at=None,
    )
    if old:
        d.update("user_memories", "account_id=%s and attribute=%s", [aid, key], fields)
    else:
        d.insert(
            "user_memories",
            memory_id=uid("mem"),
            account_id=aid,
            attribute=key,
            **fields,
        )


def commit(job, facts):
    aid = job["account_id"]
    with db() as d:
        d.one("select account_id from accounts where account_id=%s for update", aid)
        if not d.run(
            "update memory_jobs set state='done',lease=null where seq=%s and state='pending' and lease=%s",
            job["seq"],
            job["lease"],
        ):
            return
        if d.one(
            "select version from user_memories where account_id=%s and attribute='*' and version>=%s for update",
            aid,
            job["seq"],
        ):
            return
        for key, (category, value) in facts.items():
            _put(d, job, key, category, value)


def forget(aid, rid, keys):
    with db() as d:
        d.one("select account_id from accounts where account_id=%s for update", aid)
        job = d.one(
            "select * from memory_jobs where account_id=%s and run_id=%s for update",
            aid,
            rid,
        )
        if not job:
            raise ValueError("missing forget event")
        if "*" in keys:
            d.run(
                """update user_memories set value=null,evidence=null,status='deleted',version=%s
                where account_id=%s and version<%s""",
                job["seq"],
                aid,
                job["seq"],
            )
        for key in keys:
            _put(d, job, key, "通用", None)
        d.run(
            "update memory_jobs set state='forgotten',lease=null where seq=%s",
            job["seq"],
        )


def remove_session(d, aid, sid):
    d.one("select account_id from accounts where account_id=%s for update", aid)
    d.run(
        "update memory_jobs set state='removed',lease=null where account_id=%s and session_id=%s and state in ('pending','waiting')",
        aid,
        sid,
    )
    d.run(
        "update user_memories set value=null,evidence=null,status='deleted' where account_id=%s and source_session_id=%s",
        aid,
        sid,
    )


def load(aid):
    with db() as d:
        rows = d.all(
            """select u.attribute,u.value from user_memories u
            join chat_sessions s on s.session_id=u.source_session_id and s.account_id=u.account_id
            where u.account_id=%s and u.status='active' and s.deleted_at is null
            and (u.expires_at is null or u.expires_at>now()) order by u.version,u.attribute""",
            aid,
        )
        return {r["attribute"]: r["value"] for r in rows}
