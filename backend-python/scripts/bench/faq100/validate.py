"""只验证数据，不发起检索或生成请求。"""

import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[3] / "quality/data/ecommerce_agent_dataset"


def read(name):
    return [json.loads(x) for x in (HERE / name).read_text("utf8").splitlines()]


def validate():
    queries = read("queries.jsonl")
    labels = read("labels.jsonl")
    assert len(queries) == len(labels) == 100
    assert len({r["id"] for r in queries}) == len({r["query"] for r in queries}) == 100
    assert (
        len({r["product_id"] for r in labels})
        == len({r["chunk_id"] for r in labels})
        == 100
    )
    kinds = Counter(r["kind"] for r in labels)
    assert kinds == {
        "口语化": 30,
        "场景化": 25,
        "隐式需求": 20,
        "别名或错字": 15,
        "多轮指代": 10,
    }
    groups = Counter(r["product_id"].split("_")[1] for r in labels)
    assert groups == dict.fromkeys(["beauty", "clothes", "digital", "food"], 25)
    used = {
        x.split("\t")[0]
        for x in (HERE.parent / "knowledge_faq.tsv").read_text("utf8").splitlines()
    }
    sources = {f.stem: f for f in SOURCE.rglob("p_*.json")}
    titles = set()
    for x, y in zip(queries, labels, strict=True):
        assert set(x) == {"id", "history", "query"} and x["id"] == y["id"]
        assert len(x["history"]) == int(y["kind"] == "多轮指代")
        assert all(h["role"] == "user" and h["content"].strip() for h in x["history"])
        pid = y["product_id"]
        product = json.loads(sources[pid].read_text("utf-8-sig"))
        pairs = product["rag_knowledge"]["official_faq"]
        titles.update(p["question"].strip() for p in pairs)
        assert product["product_id"] == pid and y["chunk_id"] not in used
        idx = int(y["chunk_id"].split("_")[-1])
        assert idx > 0 and y["chunk_id"] == f"{pid}_ck_faq_{idx:02d}"
        assert pairs[idx - 1] == {
            "question": y["original_question"],
            "answer": y["reference_answer"],
        }
    assert len(titles) == 439
    assert all(x["query"].strip() and x["query"].strip() not in titles for x in queries)
    print("PASS", groups, kinds)


if __name__ == "__main__":
    validate()
