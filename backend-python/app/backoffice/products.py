from app.core.errors import fail, require
from app.core.values import js, uid
from app.store.catalog import products


def product(d, method, mid, key, b):
    if method == "DELETE":
        require(
            d.run(
                "update products set status='deleted' where product_id=%s and merchant_id=%s",
                key,
                mid,
            )
        )
        return dict(product_id=key, status="deleted")
    if method == "POST":
        key = uid("p")
        fields = dict(
            merchant_id=mid,
            name="",
            brand="",
            category_id="",
            image_url="",
            price=0,
            market_price=0,
            stock_quantity=0,
            stock_status="in_stock",
            description="",
            recommend_reason="",
        )
        fields.update(
            {
                k + "_json": "[]"
                for k in [
                    "image_urls",
                    "tags",
                    "selling_points",
                    "risk_notes",
                    "attributes",
                    "suitable_for",
                    "not_suitable_for",
                ]
            }
        )
    else:
        fields = require(
            d.one(
                "select * from products where product_id=%s and merchant_id=%s for update",
                key,
                mid,
            )
        )
        for k in ["product_id", "created_at", "updated_at"]:
            fields.pop(k)
    for k in [
        "name",
        "brand",
        "category_id",
        "image_url",
        "price",
        "market_price",
        "stock_quantity",
        "stock_status",
        "description",
        "recommend_reason",
    ]:
        if k in b:
            fields[k] = b[k]
    for k in ["tags", "selling_points", "risk_notes"]:
        if k in b:
            fields[k + "_json"] = js(b[k])
    if (
        not fields["name"]
        or float(fields["price"]) < 0
        or int(fields["stock_quantity"]) < 0
    ):
        fail()
    if "image_url" in b:
        fields["image_urls_json"] = js([b["image_url"]])
    sku = dict(
        sku_name=fields["name"],
        price=fields["price"],
        stock_quantity=fields["stock_quantity"],
        stock_status=fields["stock_status"],
    )
    if method == "POST":
        d.insert("products", product_id=key, **fields)
        d.insert(
            "product_skus",
            product_id=key,
            sku_id=uid("sku"),
            is_default=True,
            specs_json="{}",
            **sku,
        )
    else:
        d.update("products", "product_id=%s", [key], fields)
        d.update("product_skus", "product_id=%s and is_default=1", [key], sku)
    return products(d, key, mid, all_status=True)
