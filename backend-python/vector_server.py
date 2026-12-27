"""Private Milvus Lite service. Run with the local vector-env interpreter."""

import os
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path

home = Path(__file__).resolve().parent
bench = sys.argv[1:] == ["--bench-v1"]
root = home / (".local/bench/v1/vectors" if bench else ".vectors")
root.mkdir(exist_ok=True)
os.environ["SHOP_AI_HOME"] = str(root)
os.environ["SHOP_LOCAL_TOKEN"] = (
    os.environ.get("SHOP_LOCAL_TOKEN")
    or (home.parents[1] / "xzxg-local/local.key").read_text().strip()
)
if not os.environ["SHOP_LOCAL_TOKEN"]:
    raise RuntimeError("Missing local token")
sys.path.insert(0, str(home.parent / "deployments/local-ai"))
import serve  # noqa: E402
from pymilvus import MilvusClient  # noqa: E402
from vectors import SCHEMA  # noqa: E402

client = MilvusClient(str(root / "shop.db"))


def run(path, body):
    name = body["collectionName"]
    key, dim = SCHEMA[name]
    op = path.removeprefix("/v2/vectordb/")
    data = {}
    if op == "collections/create":
        if not client.has_collection(name):
            client.create_collection(
                collection_name=name,
                dimension=dim,
                primary_field_name=key,
                id_type="string",
                max_length=256,
                vector_field_name="embedding",
                metric_type="COSINE",
                enable_dynamic_field=True,
            )
        client.load_collection(name)
    elif op == "collections/get_stats":
        data["rowCount"] = (
            client.get_collection_stats(name)["row_count"]
            if client.has_collection(name)
            else 0
        )
    elif op == "entities/manifest":
        data = {
            r[key]: r.get("digest", "")
            for r in client.query(
                collection_name=name,
                filter="",
                output_fields=[key, "digest"],
                limit=16384,
            )
        }
    elif op == "entities/delete":
        client.delete(collection_name=name, ids=body["ids"])
        client.flush(name)
    elif op == "entities/upsert":
        client.upsert(collection_name=name, data=body["data"])
        client.flush(name)
    elif op == "entities/search":
        hits = client.search(
            collection_name=name,
            data=body["data"],
            anns_field="embedding",
            limit=body["limit"],
            output_fields=body["outputFields"],
            search_params={"metric_type": "COSINE"},
        )[0]
        data = [dict(h["entity"], id=h.id, distance=float(h["distance"])) for h in hits]
    else:
        raise ValueError(op)
    return {"code": 0, "data": data}


serve.service = "bench-v1" if bench else "python-vectors"
serve.infer = run
ThreadingHTTPServer(
    ("127.0.0.1", 19533 if bench else 19532), serve.Handler
).serve_forever()
