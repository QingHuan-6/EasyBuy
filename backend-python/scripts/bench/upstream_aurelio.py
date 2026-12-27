"""只加载官方本地索引、路由和计算模块，跳过云 SDK 的批量导入。"""

import importlib
import logging
import sys
from pathlib import Path
from types import ModuleType


def replay(root: Path, examples, queries):
    def module(name):
        key = "semantic_router" + ("." + name if name else "")
        mod = ModuleType(key)
        mod.__path__ = [str(root / "semantic_router" / Path(*name.split(".")))]
        sys.modules[key] = mod
        return mod

    module("")
    module("utils")
    module("utils.logger").logger = logging.getLogger("aurelio")
    module("routers")
    enc = module("encoders")
    from semantic_router.encoders.base import DenseEncoder, SparseEncoder

    enc.DenseEncoder = DenseEncoder
    enc.SparseEncoder = SparseEncoder
    idx = module("index")
    for name, cls in [
        ("base", "BaseIndex"),
        ("local", "LocalIndex"),
        ("hybrid_local", "HybridLocalIndex"),
    ]:
        setattr(
            idx,
            cls,
            getattr(importlib.import_module("semantic_router.index." + name), cls),
        )
    from semantic_router.route import Route
    from semantic_router.routers.indexed import IndexedRouter

    vectors = {r["query"]: r["vector"] for r in examples + queries}

    class CachedEncoder(DenseEncoder):
        def __call__(self, docs):
            return [vectors[q] for q in docs]

    routes = [
        Route(name=k, utterances=[r["query"] for r in examples if r["label"] == k])
        for k in sorted({r["label"] for r in examples})
    ]
    predictions = {}
    for aggregation in ("mean", "max", "sum"):
        router = IndexedRouter(
            encoder=CachedEncoder(name="BAAI/bge-m3"),
            routes=routes,
            aggregation=aggregation,
        )
        key = "aurelio" if aggregation == "mean" else "aurelio_" + aggregation
        predictions[key] = [router(r["query"]).name for r in queries]
    return predictions
