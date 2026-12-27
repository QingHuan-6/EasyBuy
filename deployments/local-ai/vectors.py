"""Only the Milvus REST operations used by backend/src/rag/vector_milvus.go."""
from pymilvus import MilvusClient

SCHEMA = {
    "shop_products_bgem3_v1": ("product_id", 1024),
    "shop_knowledge_bgem3_v1": ("chunk_id", 1024),
    "shop_images_qwen3vl_2b_v1": ("image_vector_id", 512),
}


def load(models):
    client = MilvusClient(str(models.parent / "shop.db"))

    def run(path, body):
        name = body["collectionName"]
        primary, dim = SCHEMA[name]
        op = path.removeprefix("/v2/vectordb/")
        data = {}
        if op == "collections/create":
            if body["dimension"] != dim or body["primaryFieldName"] != primary:
                raise ValueError("schema mismatch")
            if not client.has_collection(name):
                client.create_collection(collection_name=name, dimension=dim,
                                         primary_field_name=primary, id_type="string",
                                         max_length=256, vector_field_name="embedding",
                                         metric_type="COSINE", enable_dynamic_field=True)
        elif op == "collections/describe":
            if not client.has_collection(name):
                return {"code": 100, "message": "collection not found"}
            data = {"load": "LoadStateLoaded",
                    "fields": [{"name": "embedding", "type": "FloatVector",
                                "params": [{"key": "dim", "value": str(dim)}]}],
                    "indexes": [{"fieldName": "embedding", "metricType": "COSINE"}]}
        elif op == "collections/load":
            client.load_collection(name)
        elif op == "collections/get_stats":
            if client.has_collection(name):
                data["rowCount"] = client.get_collection_stats(name)["row_count"]
        elif op == "entities/upsert":
            client.upsert(collection_name=name, data=body["data"])
            client.flush(name)
        elif op == "entities/search":
            hits = client.search(collection_name=name, data=body["data"], anns_field="embedding",
                                 limit=body["limit"], output_fields=body["outputFields"],
                                 search_params={"metric_type": "COSINE"})[0]
            data = [dict(h["entity"], id=h.id, distance=float(h["distance"])) for h in hits]
        else:
            raise ValueError("unsupported Milvus operation")
        return {"code": 0, "data": data}
    return run
