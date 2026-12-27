"""小规模示例库使用归一化向量精确检索，索引只存向量，不从磁盘加载提示词。"""

import hashlib
import json
import math
from functools import lru_cache
from operator import mul
from pathlib import Path

from .examples import CASES

INDEX = Path(__file__).resolve().parents[3] / ".local/case-router/bge-m3.json"


def context(history, query):
    return "。".join([*(s[-160:] for s in history[-3:]), query[:512]])


TEXTS = [context(c.history, c.query) for c in CASES]
VERSION = hashlib.sha256(json.dumps(["BAAI/bge-m3", TEXTS]).encode()).hexdigest()


def validate(v):
    if (
        not isinstance(v, list)
        or len(v) != 1024
        or not math.isclose(math.hypot(*v), 1, abs_tol=0.001)
    ):
        raise ValueError("invalid BGE-M3 vector")
    return v


def save(rows):
    if len(rows) != len(TEXTS):
        raise ValueError("incomplete index")
    data = dict(version=VERSION, vectors=[validate(v) for v in rows])
    INDEX.parent.mkdir(exist_ok=True, parents=True)
    tmp = INDEX.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf8")
    tmp.replace(INDEX)
    load.cache_clear()


@lru_cache(maxsize=1)
def load():
    data = json.loads(INDEX.read_bytes())
    if data["version"] != VERSION or len(data["vectors"]) != len(TEXTS):
        raise ValueError("rebuild case index")
    return [validate(v) for v in data["vectors"]]


def nearest(vector, rows, k=4):
    validate(vector)
    scores = [sum(map(mul, vector, v)) for v in rows]
    return [
        (i, round(scores[i], 5))
        for i in sorted(range(len(rows)), key=scores.__getitem__, reverse=True)[:k]
    ]
