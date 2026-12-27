"""Compare ordered citations on identical test queries without any model calls."""

import argparse
import json
from pathlib import Path


def read(path):
    report = json.loads(path.read_text("utf8"))
    rows = report["results"]
    cases = {r["id"]: r for r in rows}
    if not cases or len(cases) != len(rows):
        raise ValueError("Empty dataset or duplicate case ID")
    return cases


def compare(go, python):
    if go.keys() != python.keys():
        raise ValueError("Case IDs differ")
    changed = []
    changed_rank = []
    for key, a in go.items():
        b = python[key]
        for name in ("query", "expected_product_ids", "expected_chunk_ids"):
            if a[name] != b[name]:
                raise ValueError(f"Different {name} for {key}")
        if a["recalled"] != b["recalled"]:
            changed.append(key)
        if a["best_rank"] != b["best_rank"]:
            changed_rank.append(key)
    return dict(
        total=len(go),
        identical=len(go) - len(changed),
        changed_cases=changed,
        changed_best_rank=changed_rank,
    )


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("go", type=Path)
    args.add_argument("python", type=Path)
    paths = args.parse_args()
    print(
        json.dumps(
            compare(read(paths.go), read(paths.python)), ensure_ascii=False, indent=2
        )
    )
