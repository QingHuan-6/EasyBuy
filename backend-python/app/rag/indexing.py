"""Reconcile only the Python Milvus instance with committed MySQL data."""

import asyncio
import base64
import logging
import threading

import httpx

from app.core.settings import DATA, ROOT
from app.core.values import js, public, sha
from app.objectstore.objects import file_bytes
from app.rag import vectors as rag
from app.store.mysql import db

dirty = threading.Event()
lock = threading.Lock()
log = logging.getLogger("app.index")


def snapshot():
    rows = {k: {} for k in rag.COLLECTIONS}
    with db() as d:
        products = d.all("""select p.* from products p join merchants m using(merchant_id)
            where p.status='active' and m.status='active' order by p.product_id""")
        chunks = d.all(
            "select chunk_id,title,snippet,source from knowledge_chunks order by sort_order,chunk_id"
        )
    for raw in products:
        p = public(raw)
        pid = p["product_id"]
        base = {k: p[k] for k in ("product_id", "merchant_id", "brand", "category_id")}
        attrs = p.get("attributes") or []
        text = "\n".join(
            [
                p["name"],
                p["brand"],
                p["category_id"],
                " ".join(p["tags"]),
                " ".join(p["selling_points"]),
                " ".join(
                    str(a.get("key", "")) + "：" + str(a.get("value", ""))
                    for a in attrs
                    if isinstance(a, dict)
                ),
                " ".join(p["suitable_for"]),
                p["recommend_reason"],
                p["description"],
            ]
        )
        rows["products"][pid] = dict(
            base,
            status=p["status"],
            price=float(p["price"]),
            stock_status=p["stock_status"],
            text=text,
        )
        for i, source in enumerate(p.get("image_urls") or [p.get("image_url")]):
            if not source:
                continue
            key = f"img_{pid}_{i}"
            rows["product_images"][key] = dict(
                base,
                image_vector_id=key,
                image_url=source,
                image_type="main" if i == 0 else "detail",
            )
    for row in chunks:
        key = row["chunk_id"]
        rows["knowledge"][key] = dict(
            chunk_id=key,
            source=row["source"],
            text=row["title"] + "\n" + row["snippet"],
        )
    return rows


def image_vector(source):
    for prefix, root in [
        ("/api/v1/assets/ecommerce_agent_dataset/", DATA),
        ("/api/v1/uploads/avatar/", ROOT / "backend-python/uploads/avatar"),
    ]:
        if source.startswith(prefix):
            path = (root / source[len(prefix) :]).resolve()
            if not path.is_relative_to(root.resolve()) or path.suffix.lower() not in (
                ".jpg",
                ".jpeg",
                ".webp",
                ".png",
            ):
                raise ValueError("Invalid asset")
            source = (
                "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode()
            )
            break
    if source.startswith("/api/v1/files/"):
        data, mime = file_bytes({"role": "admin"}, source.split("/")[-1])
        if not mime.startswith("image/"):
            raise ValueError("Not an image")
        source = "data:" + mime + ";base64," + base64.b64encode(data).decode()
    if not source.startswith(("data:image/", "https://images.unsplash.com/")):
        raise ValueError("Unsupported image source")
    return rag.post(
        rag.GPU
        + "/api/v1/services/embeddings/multimodal-embedding/multimodal-embedding",
        {"input": {"contents": [{"image": source}]}},
    )["output"]["embeddings"][0]["embedding"]


def reconcile(kind, rows):
    rag.vector(kind, "collections/create")
    old = rag.vector(kind, "entities/manifest")
    changed = []
    for key, row in rows.items():
        digest = sha(js(row))
        if old.get(key) != digest:
            changed.append(dict(row, digest=digest))
    stale = sorted(old.keys() - rows.keys())
    if stale:
        rag.vector(kind, "entities/delete", ids=stale)
    failed = 0
    for first in range(0, len(changed), 10):
        batch = changed[first : first + 10]
        if kind == "product_images":
            valid = []
            for item in batch:
                try:
                    item["embedding"] = image_vector(item["image_url"])
                    valid.append(item)
                except (httpx.HTTPError, ValueError, OSError):
                    failed += 1
                    if item["image_vector_id"] in old:
                        rag.vector(
                            kind, "entities/delete", ids=[item["image_vector_id"]]
                        )
            batch = valid
        else:
            result = rag.post(
                rag.GPU + "/v1/embeddings",
                dict(input=[item.pop("text") for item in batch]),
            )["data"]
            for item, vector in zip(
                batch, sorted(result, key=lambda x: x["index"]), strict=True
            ):
                item["embedding"] = vector["embedding"]
        if batch:
            rag.vector(kind, "entities/upsert", data=batch)
    return dict(updated=len(changed) - failed, deleted=len(stale), failed=failed)


def sync():
    if rag.MILVUS != "http://127.0.0.1:19532":
        raise RuntimeError("Refusing to write outside Python index")
    with lock:
        return {kind: reconcile(kind, rows) for kind, rows in snapshot().items()}


async def worker():
    dirty.set()
    while True:
        if dirty.is_set():
            dirty.clear()
            try:
                changes = await asyncio.to_thread(sync)
                if any(r["failed"] for r in changes.values()):
                    log.warning("Skipped unavailable images: %s", changes)
            except Exception as exc:
                log.warning("Index synchronization failed: %s", type(exc).__name__)
                dirty.set()
                await asyncio.sleep(15)
        await asyncio.sleep(1)


if __name__ == "__main__":
    print(sync())
