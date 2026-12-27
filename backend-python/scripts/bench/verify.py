"""校验原始标注、集合隔离、交易结果和文件摘要，导出不含答案的输入。"""

import hashlib
import json
from collections import Counter
from pathlib import Path

from app.core.settings import defaults

from .build import OUT, RAW, SEED, SOURCES, read, save, valid


def verify():
    if not __debug__:
        raise RuntimeError("run without -O")

    def load(name):
        return list(read(OUT / (name + ".jsonl")))

    products = {x["id"]: x for x in load("catalog")}
    images = {x["id"]: x for x in load("visual_products")}
    assert len(products) == len(load("catalog")) == 5000
    text, visual, agent = map(load, ["text", "visual", "agent"])
    assert len(text) == 150 and len(visual) == 40 and len(agent) == 110
    assert len({x["task"] for x in text}) == 48
    original = {
        (x["query"], x["content_id"]): int(x["score"])
        for x in read(RAW / "emcr_benchmark.jsonl")
    }
    labels = {
        r["idx"]: {x["item_id"]: x["final_grade"] for x in r["items"]}
        for r in read(RAW / "mipr_annotation.jsonl")
    }
    inputs = []
    answers = []
    split_items = {"dev": set(), "test": set()}
    for kind, rows, catalog in [("text", text, products), ("visual", visual, images)]:
        for r in rows:
            ids = r["candidates"]
            assert (
                len(set(ids)) == len(ids)
                and set(ids) == r["grades"].keys()
                and set(ids) <= catalog.keys()
            )
            split_items[r["split"]].update(ids)
            if kind == "text":
                assert set(r["grades"].values()) == {0, 1, 2, 3}
                assert all(original[r["query"], i] == r["grades"][i] for i in ids)
            else:
                assert Counter(r["grades"].values()) == dict(
                    L1=2, L2=2, N1=2, N2=4, N3=5
                )
                assert all(labels[r["id"][5:]][i] == r["grades"][i] for i in ids)
            inputs.append(
                dict(
                    kind=kind,
                    **{k: v for k, v in r.items() if k not in ("task", "grades")},
                )
            )
            answers.append(dict(id=r["id"], grades=r["grades"]))
    assert split_items["dev"].isdisjoint(split_items["test"])
    policy = json.loads(
        defaults["prompts"]["agent.prompt.intent_tool_policy"]["content"]
    )
    for r in agent:
        state = r["state"]
        exp = r["expected"]
        if r["kind"] == "intent":
            assert exp["intent"] in policy
        else:
            ids = state["history"][-1]["product_ids"]
            assert (
                len(set(ids)) == 3
                and set(ids) <= products.keys()
                and set(ids) <= split_items[r["split"]]
            )
            if r["kind"] in {"memory", "decision"}:
                assert exp["product_id"] in ids and not exp["writes"]
            if r["kind"] == "transaction":
                before = {x["product_id"]: x["quantity"] for x in state["cart"]}
                after = exp["cart"]
                changed = [i for i in ids if before.get(i) != after.get(i)]
                assert len(changed) == 1 and set(after) <= set(ids)
                i = changed[0]
                op = (
                    "delete"
                    if i not in after
                    else "add"
                    if i not in before
                    else "update"
                )
                assert exp["writes"] == [op + "_cart_item"] and all(
                    0 < n <= products[k]["stock"] for k, n in after.items()
                )
        inputs.append({k: v for k, v in r.items() if k not in ("source", "expected")})
        answers.append(dict(id=r["id"], **exp))
    assert len({x["id"] for x in inputs}) == 300
    assert len({x["query"] for x in inputs}) == 300
    assert Counter(x["split"] for x in inputs) == dict(dev=60, test=240)
    media = [x for x in load("media") if x["path"].startswith("MIPR/")]
    assert {x["path"] for x in media} == {
        x["image"] for x in visual + list(images.values())
    }
    assert all(valid(OUT / "images" / x["path"], x["meta"]) for x in media)
    for s in ("dev", "test"):
        save(s, [x for x in inputs if x["split"] == s])
    save("answers", answers)
    report = dict(
        seed=SEED,
        sources=SOURCES,
        products=len(products),
        visual_products=len(images),
        image_bytes=sum(x["meta"]["size"] for x in media),
        tasks=Counter(x["kind"] for x in inputs),
        split=Counter(x["split"] for x in inputs),
    )
    print(report)
    report["sha256"] = {
        f.name: hashlib.sha256(f.read_bytes()).hexdigest()
        for f in sorted(OUT.glob("*.jsonl"))
    }
    locked = json.loads(Path(__file__).with_name("manifest.lock.json").read_bytes())
    if locked != json.loads(json.dumps(report)):
        raise ValueError("v1 lock mismatch")
    ref = OUT / "manifest.json"
    if ref.exists() and json.loads(ref.read_bytes()) != json.loads(json.dumps(report)):
        raise ValueError("manifest mismatch")
    ref.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf8")


if __name__ == "__main__":
    verify()
