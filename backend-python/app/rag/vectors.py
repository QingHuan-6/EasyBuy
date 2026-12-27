import logging
from datetime import datetime

import httpx

from app.configcenter import configuration
from app.core.settings import TOKEN
from app.rag import ranking

log = logging.getLogger("shop")
GPU = "http://127.0.0.1:18001"
MILVUS = "http://127.0.0.1:19532"
COLLECTIONS = {
    "products": ("shop_products_bgem3_v1", "product_id", 1024),
    "knowledge": ("shop_knowledge_bgem3_v1", "chunk_id", 1024),
    "product_images": ("shop_images_qwen3vl_2b_v1", "image_vector_id", 512),
}
client = httpx.Client(trust_env=False, timeout=45)


def post(url, payload):
    return (
        client.post(
            url,
            json=payload,
            headers={"Authorization": "Bearer " + TOKEN},
            timeout=45,
        )
        .raise_for_status()
        .json()
    )


def vector(kind, op, **kw):
    data = post(
        MILVUS + "/v2/vectordb/" + op, dict(collectionName=COLLECTIONS[kind][0], **kw)
    )
    if data.get("code") != 0:
        raise ValueError("Milvus unavailable")
    return data["data"]


def status():
    result = []
    for kind, (name, key, dim) in COLLECTIONS.items():
        try:
            count = int(vector(kind, "collections/get_stats").get("rowCount", 0))
        except (httpx.HTTPError, ValueError):
            count = 0
        result.append(
            dict(
                name=name,
                kind=kind,
                primary_key=key,
                vector_key="embedding",
                metric_type="COSINE",
                dimension=dim,
                row_count=count,
                load_state="LoadStateLoaded" if count else "",
            )
        )
    return dict(
        enabled=bool(TOKEN) and configuration.value("vector.enabled") == "true",
        ready=all(i["row_count"] for i in result),
        address=MILVUS,
        collections=result,
        updated_at=datetime.now().astimezone().isoformat(),
    )


def embed(text):
    return post(GPU + "/v1/embeddings", {"input": [text]})["data"][0]["embedding"]


def hits(kind, vec, limit):
    fields = [COLLECTIONS[kind][1]]
    if kind == "product_images":
        fields += ["product_id", "image_url", "image_type"]
    return vector(kind, "entities/search", data=[vec], limit=limit, outputFields=fields)


def recall(query, kind, limit=40):
    if not TOKEN or configuration.value("vector.enabled") != "true":
        return {}
    try:
        return {
            r[COLLECTIONS[kind][1]]: float(r["distance"])
            for r in hits(kind, embed(query), limit)
            if float(r["distance"]) >= ranking.setting("vector.min_score", 0.58)
        }
    except (ValueError, httpx.HTTPError, KeyError):
        log.warning("Vector search unavailable; using lexical candidates")
        return {}
