"""仅初始化隔离库。重复执行只校验已有商品，拒绝覆盖。"""

import os
import re

import httpx

from app.core.values import js, sha
from app.store.mysql import db

from .build import OUT, read

SOURCE = "xzxg_python_test"
TARGET = "xzxg_bench_v1"


def populate():
    catalog = list(read(OUT / "catalog.jsonl"))
    assert len(catalog) == 5000
    os.environ["SHOP_DB"] = SOURCE
    with db() as d:
        print("source", d.one("select count(*) n from products"))
        if not d.one(
            "select schema_name from information_schema.schemata where schema_name=%s",
            TARGET,
        ):
            tables = [next(iter(r.values())) for r in d.all("show tables")]
            d.run(f"create database {TARGET} character set utf8mb4")
            for t in tables:
                if not re.fullmatch("[a-z0-9_]+", t):
                    raise ValueError(t)
                d.run(f"create table {TARGET}.{t} like {SOURCE}.{t}")
    os.environ["SHOP_DB"] = TARGET
    with db() as d:
        if not d.one("select product_id from products limit 1"):
            d.run(f"""insert into accounts(account_id,username,password_hash,display_name,role,merchant_id)
   select account_id,username,password_hash,display_name,role,merchant_id from {SOURCE}.accounts where username in ('user','admin')""")
            merchants = {}
            categories = {}
            rows = []
            skus = []
            for n, x in enumerate(catalog):
                mid = "m_" + sha(x["shop"])[:16]
                cid = "c_" + sha(x["category"])[:16]
                merchants[mid] = x["shop"]
                categories[cid] = x["category"]
                attrs = [dict(key=k, value=v) for k, v in x["attributes"].items()]
                rows.append(
                    (
                        x["id"],
                        mid,
                        x["title"],
                        x["brand"],
                        cid,
                        x["price"],
                        x["price"],
                        x["stock"],
                        js(x["category"].split("-")),
                        js(attrs),
                        x["category"],
                        n,
                    )
                )
                skus.append(("sku_" + x["id"], x["id"], x["price"], x["stock"]))
            with d.conn.cursor() as c:
                c.executemany(
                    "insert into merchants(merchant_id,name,description,status) values (%s,%s,'','active')",
                    list(merchants.items()),
                )
                c.executemany(
                    "insert into categories(category_id,name) values (%s,%s)",
                    list(categories.items()),
                )
                c.executemany(
                    """insert into products(product_id,merchant_id,name,brand,category_id,price,market_price,stock_quantity,tags_json,attributes_json,description,sort_order,image_url,image_urls_json,stock_status,selling_points_json,recommend_reason,risk_notes_json,suitable_for_json,not_suitable_for_json,status)
    values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'','[]','in_stock','[]','','[]','[]','[]','active')""",
                    rows,
                )
                c.executemany(
                    """insert into product_skus(sku_id,product_id,price,stock_quantity,sku_name,stock_status,specs_json,is_default) values (%s,%s,%s,%s,'默认规格','in_stock','[]',1)""",
                    skus,
                )
        records = d.all(
            "select p.product_id,p.name,p.price,p.stock_quantity from products p join product_skus s using(product_id) join merchants m using(merchant_id) join categories c using(category_id) where s.is_default=1 and s.stock_quantity=p.stock_quantity and s.price=p.price"
        )
        assert len(records) == 5000 and {
            (r["product_id"], r["name"], float(r["price"]), r["stock_quantity"])
            for r in records
        } == {(x["id"], x["title"], round(x["price"], 2), x["stock"]) for x in catalog}
        print(TARGET, len(records), flush=True)


def index():
    from app.rag import indexing, vectors

    vectors.MILVUS = "http://127.0.0.1:19533"
    if (
        httpx.get(vectors.MILVUS + "/health", trust_env=False).json()["service"]
        != "bench-v1"
    ):
        raise RuntimeError("bench service required")
    rows = indexing.snapshot()["products"]
    assert len(rows) == 5000
    print(indexing.reconcile("products", rows))
    assert set(vectors.vector("products", "entities/manifest")) == set(rows)
    print("verified", len(rows))


if __name__ == "__main__":
    populate()
    index()
