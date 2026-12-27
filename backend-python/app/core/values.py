import hashlib
import json
import re
import secrets
import time
from datetime import datetime
from decimal import Decimal

from app.core.errors import fail


def uid(prefix):
    return f"{prefix}_{time.time_ns()}{secrets.token_hex(5)}"


def sha(s):
    return hashlib.sha256(s.encode() if isinstance(s, str) else s).hexdigest()


def js(x):
    return json.dumps(x, ensure_ascii=False, default=str, separators=(",", ":"))


def public(d):
    if not d:
        return d
    out = {}
    for k, v in d.items():
        if k in ("password_hash",) or v is None:
            continue
        if v == "" and (
            (
                ("promotion_id" in d or "coupon_id" in d)
                and k in ("category_id", "product_id", "merchant_id")
            )
            or ("document_id" in d and k in ("source_url", "content_hash"))
        ):
            continue
        if k.endswith("_json") and k != "metadata_json":
            k = k[:-5]
            v = json.loads(v) if isinstance(v, str) else v
        elif isinstance(v, Decimal):
            v = str(v)
        elif isinstance(v, datetime):
            v = v.astimezone().isoformat()
        elif k in ("selected", "stackable", "is_secret"):
            v = bool(v)
        out[k] = v
    return out


def camel(d):
    return {
        re.sub("_([a-z])", lambda m: m[1].upper(), k): v for k, v in public(d).items()
    }


def page(items, q):
    try:
        p = max(1, min(100000, int(q.get("page", 1))))
        n = max(1, min(100, int(q.get("page_size", 10))))
    except ValueError:
        fail()
    return dict(items=items[(p - 1) * n : p * n], total=len(items), page=p, page_size=n)
