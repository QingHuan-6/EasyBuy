"""在固定留出集上检查示例召回。只读取缓存向量，不调用云模型。"""

import json
import re
import unicodedata
from pathlib import Path

from app.agent.case_router.examples import CASES, FAQ
from app.agent.case_router.index import load, nearest


def key(q):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", q).lower())


def main():
    rows = load()
    path = (
        Path(__file__).resolve().parents[2]
        / ".local/bench/local-router-v1/features.jsonl"
    )
    test = [
        r
        for line in path.read_text("utf8").splitlines()
        if (r := json.loads(line))["split"] == "test"
    ]
    if len(test) != 49:
        raise ValueError("unexpected holdout")
    repeated = {key(c.query) for c in CASES + FAQ} & {key(r["query"]) for r in test}
    if repeated:
        raise ValueError(f"duplicate examples {repeated}")
    ranks = []
    for r in test:
        intents = [CASES[i].intent for i, _ in nearest(r["vector"], rows)]
        ranks.append(intents.index(r["label"]) + 1 if r["label"] in intents else 99)
    print({f"hit@{k}": sum(x <= k for x in ranks) for k in (1, 2, 4)}, "n", len(test))


if __name__ == "__main__":
    main()
