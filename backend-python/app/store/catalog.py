from app.core import tokenize
from app.core.errors import require
from app.core.values import camel, public
from app.domain import ProductCard, ProductDetail


def categories(d):
    rows = {
        x["category_id"]: camel(x)
        for x in d.all(
            "select category_id,parent_id,name from categories order by sort_order,category_id"
        )
    }
    roots = []
    for x in rows.values():
        parent = rows.get(x["parentId"])
        if parent:
            parent.setdefault("children", []).append(x)
        else:
            roots.append(x)
    return roots


def products(d, pid=None, mid=None, category=None, keyword="", all_status=False):
    fields = 'p.product_id,coalesce(s.sku_id,"") sku_id,p.merchant_id,m.name merchant_name,p.name,p.brand,p.category_id,p.image_url,p.price,p.market_price,p.stock_status,p.status,p.tags_json,p.selling_points_json,p.recommend_reason,p.risk_notes_json'
    if pid:
        fields += ",p.image_urls_json,p.stock_quantity,p.attributes_json,p.suitable_for_json,p.not_suitable_for_json,p.description"
    sql = (
        "select "
        + fields
        + " from products p join merchants m using(merchant_id) left join categories c using(category_id) left join product_skus s on p.product_id=s.product_id and s.is_default=true where 1=1"
    )
    args = []
    if not all_status:
        sql += " and p.status='active' and m.status='active'"
    if pid:
        sql += " and p.product_id=%s"
        args.append(pid)
    if mid is not None:
        sql += " and p.merchant_id=%s"
        args.append(mid)
    if category:
        sql += " and (p.category_id=%s or c.parent_id=%s)"
        args += [category, category]
    if keyword:
        terms = list(dict.fromkeys([keyword.lower()] + tokenize.terms(keyword)))[:10]
        sql += (
            " and ("
            + " or ".join(
                "p.name like %s or p.brand like %s or c.name like %s or p.tags_json like %s or p.selling_points_json like %s"
                for _ in terms
            )
            + ")"
        )
        args += ["%" + t + "%" for t in terms for _ in range(5)]
    model = ProductDetail if pid else ProductCard
    rows = [
        model.model_validate(camel(row)).wire()
        for row in d.all(sql + " order by p.sort_order,p.product_id", *args)
    ]
    return require(rows, "product_not_found", "商品不存在")[0] if pid else rows


def products_by_ids(d, ids):
    """按商品 ID 集合读取上架中的商品卡片，字段与 products() 的非详情分支一致。"""
    ids = list(dict.fromkeys(x for x in ids if x))
    if not ids:
        return []
    fields = 'p.product_id,coalesce(s.sku_id,"") sku_id,p.merchant_id,m.name merchant_name,p.name,p.brand,p.category_id,p.image_url,p.price,p.market_price,p.stock_status,p.status,p.tags_json,p.selling_points_json,p.recommend_reason,p.risk_notes_json'
    sql = (
        "select "
        + fields
        + " from products p join merchants m using(merchant_id) left join categories c using(category_id) left join product_skus s on p.product_id=s.product_id and s.is_default=true"
        + " where p.status='active' and m.status='active' and p.product_id in ("
        + ",".join(["%s"] * len(ids))
        + ") order by p.sort_order,p.product_id"
    )
    return [
        ProductCard.model_validate(camel(row)).wire() for row in d.all(sql, *ids)
    ]


def active_merchants(d):
    return list(
        map(
            camel,
            d.all(
                "select merchant_id,name,logo_url,description,service_phone,status from merchants where status='active' order by merchant_id"
            ),
        )
    )


def skus(d, pid):
    return list(
        map(
            camel,
            d.all(
                "select sku_id,product_id,sku_name,price,stock_quantity,stock_status,specs_json from product_skus where product_id=%s order by sku_id",
                pid,
            ),
        )
    )


def promotion_rules(d):
    return list(
        map(
            public,
            d.all(
                "select * from promotion_rules order by created_at desc,promotion_id desc"
            ),
        )
    )


def active_promotions(d):
    return list(
        map(
            public,
            d.all(
                "select * from promotion_rules where status='active' and now() between start_at and end_at"
            ),
        )
    )
