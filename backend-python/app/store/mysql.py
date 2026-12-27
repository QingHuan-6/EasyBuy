import os
from contextlib import contextmanager

import pymysql

from app.core.errors import fail
from app.core.settings import setting


class DB:
    def __init__(self, conn):
        self.conn = conn

    def all(self, sql, *args):
        with self.conn.cursor() as c:
            c.execute(sql, args or None)
            return list(c.fetchall())

    def one(self, sql, *args):
        rows = self.all(sql, *args)
        return rows[0] if rows else None

    def run(self, sql, *args):
        with self.conn.cursor() as c:
            return c.execute(sql, args or None)

    def insert(self, table, **fields):
        # Identifiers are supplied only by application code or fixed allowlists.
        cols = ",".join(fields)
        vals = ",".join(["%s"] * len(fields))
        return self.run(
            f"insert into {table} ({cols}) values ({vals})", *fields.values()
        )

    def update(self, table, where, args, fields):
        if not fields:
            fail()
        cols = ",".join(k + "=%s" for k in fields)
        return self.run(
            f"update {table} set {cols} where {where}", *fields.values(), *args
        )


def db():
    return transaction()


@contextmanager
def transaction():
    conn = pymysql.connect(
        host="127.0.0.1",
        port=int(os.getenv("SHOP_PORT_DB", "13306")),
        user=os.getenv("SHOP_USER_DB", "root"),
        password=setting("SHOP_DB_PASSWORD", "db.key"),
        database=os.getenv("SHOP_DB", "xzxg_python_test"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=4,
        read_timeout=20,
    )
    try:
        yield DB(conn)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
