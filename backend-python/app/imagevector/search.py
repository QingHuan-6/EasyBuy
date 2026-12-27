import base64
import time

import httpx

from app.configcenter import configuration
from app.core.errors import fail
from app.core.settings import DATA
from app.objectstore.objects import file_bytes
from app.rag import ranking
from app.rag.vectors import GPU, hits, post
from app.store.catalog import products
from app.store.mysql import db


def image(a, b):
    start = time.monotonic()
    url = b.get("image_url", "")
    fid = b.get("file_id") or (
        url.split("/")[-1] if url.startswith("/api/v1/files/") else ""
    )
    if fid or b.get("object_key"):
        raw, mime = file_bytes(a, fid or b["object_key"], not fid)
    elif a["role"] == "admin" and url.startswith(
        "quality/data/ecommerce_agent_dataset/"
    ):
        path = (
            DATA / url.removeprefix("quality/data/ecommerce_agent_dataset/")
        ).resolve()
        if not path.is_relative_to(DATA) or path.suffix.lower() not in (
            ".jpg",
            ".png",
            ".webp",
            ".jpeg",
        ):
            fail()
        raw = path.read_bytes()
        mime = "image/jpeg"
    elif url.startswith("data:image/"):
        mime = "image/jpeg"
        raw = base64.b64decode(url.split(",", 1)[1], validate=True)
    else:
        fail("invalid_image", "请上传图片")
    if not mime.startswith("image/"):
        fail()
    t1 = time.monotonic()
    source = "data:" + mime + ";base64," + base64.b64encode(raw).decode()
    v = post(
        GPU + "/api/v1/services/embeddings/multimodal-embedding/multimodal-embedding",
        {"input": {"contents": [{"image": source}]}},
    )["output"]["embeddings"][0]["embedding"]
    t2 = time.monotonic()
    unavailable = configuration.value("vector.enabled") != "true"
    try:
        ranked = (
            []
            if unavailable
            else [
                x
                for x in hits(
                    "product_images", v, min(80, max(1, int(b.get("top_k") or 5)))
                )
                if float(x["distance"]) >= ranking.setting("vector.min_score", 0.50)
            ]
        )
    except (ValueError, httpx.HTTPError):
        ranked = []
        unavailable = True
    with db() as d:
        cards = {p["productId"]: p for p in products(d)}
    items = [
        cards[k] for k in dict.fromkeys(x["product_id"] for x in ranked) if k in cards
    ]
    end = time.monotonic()
    return dict(
        relevance_status="matched" if items else "no_match",
        match_status="ok"
        if items
        else "image_vector_index_unavailable"
        if unavailable
        else "no_vector_hit",
        items=items,
        durations=dict(
            total_ms=int(1000 * (end - start)),
            download_ms=int(1000 * (t1 - start)),
            embedding_ms=int(1000 * (t2 - t1)),
            vector_search_ms=int(1000 * (end - t2)),
            rerank_ms=0,
        ),
    )
