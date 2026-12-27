import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "quality/data/ecommerce_agent_dataset"
LOCAL = ROOT.parent / "xzxg-local"


def setting(env, path):
    return os.getenv(env) or (
        (LOCAL / path).read_text().strip() if (LOCAL / path).exists() else ""
    )


TOKEN = setting("SHOP_LOCAL_TOKEN", "local.key")
defaults = json.loads(Path(__file__).with_name("defaults.json").read_text("utf8"))
cfg = defaults["configs"]
for k, v in {
    "ai.active_provider": os.getenv("SHOP_LLM_PROVIDER", "deepseek"),
    "ai.dmxapi.base_url": "https://www.dmxapi.cn/v1",
    "ai.deepseek.base_url": "https://api.deepseek.com",
    "embedding.base_url": "http://127.0.0.1:18001/v1",
    "embedding.model": "BAAI/bge-m3",
    "image_embedding.base_url": "http://127.0.0.1:18001",
    "image_embedding.model": "Qwen/Qwen3-VL-Embedding-2B",
    "image_embedding.dimension": "512",
    "retrieval.product.rerank.base_url": "http://127.0.0.1:18001",
    "retrieval.product.rerank.model": "BAAI/bge-reranker-v2-m3",
    "milvus.address": "http://127.0.0.1:19532",
    "milvus.collection.products": "shop_products_bgem3_v1",
    "milvus.collection.knowledge": "shop_knowledge_bgem3_v1",
    "milvus.collection.product_images": "shop_images_qwen3vl_2b_v1",
    "minio.endpoint": "127.0.0.1:19000",
}.items():
    cfg.setdefault(
        k,
        dict(
            config_key=k,
            domain="app",
            value_type="string",
            description=k,
            is_secret=False,
        ),
    )["config_value"] = v

DMX_MODEL = os.getenv("SHOP_DMX_MODEL") or "qwen3.8-flash"
if cfg["ai.active_provider"]["config_value"] == "dmxapi":
    for key, config in cfg.items():
        if key.startswith("ai.model."):
            config["config_value"] = DMX_MODEL
    cfg["ai.enable_thinking"]["config_value"] = "false"
