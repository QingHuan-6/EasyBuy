import hmac
import re
import secrets
from datetime import datetime, timedelta

import bcrypt

from app.core.errors import fail, require
from app.core.values import public, sha, uid
from app.domain import Account
from app.store.mysql import db


def profile(a):
    return Account.model_validate(
        public(
            {
                k: v
                for k, v in a.items()
                if v != "" and k not in ["updated_at", "deleted_at", "password_hash"]
            }
        )
    ).wire()


def authenticate(token, role=None):
    if not token:
        fail("unauthorized", "请先登录", 401)
    with db() as d:
        a = d.one(
            "select a.* from accounts a join auth_tokens t using(account_id) where t.token=%s and expires_at>now() and status='active' and deleted_at is null",
            sha(token),
        )
    require(a, "unauthorized", "请先登录", 401)
    if role and a["role"] != role:
        fail("forbidden", "当前账号无权访问", 403)
    return profile(a)


def sign(b, register):
    username = b.get("username", "").strip()
    pwd = b.get("password", "").encode()
    name = b.get("display_name", "").strip() or username
    if not pwd or len(pwd) > 72:
        fail()
    with db() as d:
        a = d.one("select * from accounts where username=%s", username)
        if register:
            if (
                not re.fullmatch(r"[a-zA-Z0-9_-]{3,32}", username)
                or not 8 <= len(pwd.decode()) <= 64
                or len(name) > 32
            ):
                fail()
            if a:
                fail("username_taken", "账号已存在", 409)
            aid = uid("u")
            d.insert(
                "accounts",
                account_id=aid,
                username=username,
                display_name=name,
                password_hash=bcrypt.hashpw(pwd, bcrypt.gensalt(10)).decode(),
                role="user",
            )
            a = d.one("select * from accounts where account_id=%s", aid)
        else:
            stored = a["password_hash"] if a else ""
            ok = (
                bcrypt.checkpw(pwd, stored.encode())
                if stored.startswith("$2")
                else hmac.compare_digest(sha(pwd), stored)
            )
            if not a or not ok or a["status"] != "active" or a["deleted_at"]:
                fail("invalid_credentials", "账号或密码错误", 401)
            if not stored.startswith("$2"):
                d.run(
                    "update accounts set password_hash=%s where account_id=%s",
                    bcrypt.hashpw(pwd, bcrypt.gensalt(10)).decode(),
                    a["account_id"],
                )
        token = "tok_" + secrets.token_urlsafe(32)
        d.insert(
            "auth_tokens",
            token=sha(token),
            account_id=a["account_id"],
            expires_at=datetime.now() + timedelta(hours=24),
        )
        return dict(token=token, account=profile(a))


def manage(a, path, method, b, token):
    aid = a["account_id"]
    if method == "GET":
        return a
    with db() as d:
        if path == "auth/logout":
            d.run("delete from auth_tokens where token=%s", sha(token))
            return {"ok": True}
        if method == "DELETE":
            d.run(
                "update accounts set deleted_at=now(),status='deleted' where account_id=%s",
                aid,
            )
            d.run("delete from auth_tokens where account_id=%s", aid)
            return {"ok": True}
        keys = (
            ["display_name", "avatar_url"]
            if path == "account/profile"
            else ["phone", "email"]
        )
        d.update(
            "accounts",
            "account_id=%s",
            [aid],
            {k: b[k].strip() for k in keys if k in b},
        )
        return profile(d.one("select * from accounts where account_id=%s", aid))
