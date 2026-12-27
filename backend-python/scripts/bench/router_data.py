"""读取两版固定意图用例。同一 ID 的改写共享分组，同一文本不得重复计分。"""

import json
import random
import re
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

from app.agent.prompts.routing import GUIDE, SERVICES
from app.rag.vectors import GPU, post

from .build import HOME, read
from .shopping import tasks

OUT = HOME / "local-router-v1"
DATA = Path(__file__).resolve().parents[3] / "quality/data"
# 对向量近邻做人工审计后锁定的跨 ID 近义组。保留原始 ID 便于查证。
RELATED = {
    "ng_coupon_002": "intent_005",
    "ng_coupon_004": "intent_011",
    "ng_after_sales_003": "intent_009",
    "ng_after_sales_004": "intent_010",
    "intent_022": "intent_017",
    "intent_092": "intent_091",
}


def corpus():
    unique = {}
    for version in ("eval100", "eval"):
        for name in ("intent_cases", "non_guide_intent_cases"):
            for item in read(DATA / version / (name + ".jsonl")):
                q = item["query"].strip()
                label = item["expected_intent"]
                if label not in GUIDE and label not in SERVICES:
                    raise ValueError(label)
                if item["expected_route"] != (
                    "guide" if label in GUIDE else "non_guide"
                ):
                    raise ValueError(item["id"])
                key = re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", q).lower())
                row = dict(group=item["id"], label=label, query=q, source=version)
                if key in unique:
                    old = unique[key]
                    if old["group"] != row["group"] or old["label"] != label:
                        raise ValueError(f"需要复核重复样本 {q}")
                    continue
                unique[key] = row
    return list(unique.values())


def partition(rows):
    rows = [dict(r, family=RELATED.get(r["group"], r["group"])) for r in rows]
    # 按原版类别分层，少数样本的改写会改变具体意图，但仍需随同原例分组。
    by_label = defaultdict(list)
    primary = {}
    for row in rows:
        primary.setdefault(row["family"], row["label"])
    for group, label in primary.items():
        by_label[label].append(group)
    rng = random.Random(20261218)
    split = {}
    for label in sorted(by_label):
        groups = sorted(by_label[label])
        rng.shuffle(groups)
        n = max(1, round(len(groups) * 0.2))
        if len(groups) <= 2 * n:
            raise ValueError(f"分组不足 {label}")
        for i, g in enumerate(groups):
            split[g] = "test" if i < n else "valid" if i < 2 * n else "train"
    return [dict(r, split=split[r["family"]]) for r in rows]


def main():
    rows = partition(corpus())
    extra = [
        dict(query=q, group=c["id"], split="probe", turn=i)
        for c in tasks()
        for i, q in enumerate(c["turns"])
    ]
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "features.jsonl").open("w", encoding="utf8") as f:
        for r in rows + extra:
            start = time.perf_counter()
            v = post(GPU + "/v1/embeddings", {"input": [r["query"]]})["data"][0][
                "embedding"
            ]
            ms = (time.perf_counter() - start) * 1000
            if len(v) != 1024:
                raise ValueError("BGE-M3 dimension")
            print(
                json.dumps(dict(r, embedding_ms=ms, vector=v), ensure_ascii=False),
                file=f,
            )
    print(len(rows), len(extra))


if __name__ == "__main__":
    main()
