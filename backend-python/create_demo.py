"""Create an isolated schema exactly once, using a local Go demo as read-only source."""

import os
import re

from app.store.mysql import db

source = os.getenv("SHOP_SOURCE_DB", "xzxg_eval100_v1")
target = "xzxg_python_test"
if not re.fullmatch(r"xzxg_[a-z0-9_]+", source) or source == target:
    raise ValueError("source")
os.environ["SHOP_DB"] = source
with db() as d:
    tables = [next(iter(row.values())) for row in d.all("show tables")]
    assert {"accounts", "product_skus", "stored_files", "agent_runs"} <= set(tables)
    d.run(f"create database {target} character set utf8mb4")
    for table in tables:
        if not re.fullmatch("[a-z_0-9]+", table):
            raise ValueError(table)
        d.run(f"create table {target}.{table} like {source}.{table}")
    for table in [
        "categories",
        "products",
        "product_skus",
        "merchants",
        "knowledge_chunks",
        "knowledge_documents",
        "promotion_rules",
        "coupons",
    ]:
        d.run(f"insert into {target}.{table} select * from {source}.{table}")
    d.run(f"""insert into {target}.accounts(account_id,username,password_hash,display_name,role,merchant_id)
        select account_id,username,password_hash,display_name,role,merchant_id from accounts where username in ('user','admin','merchant')""")
    print(
        "Isolated tables:",
        len(tables),
        d.one(f"select count(*) products from {target}.products"),
    )
