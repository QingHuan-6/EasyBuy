"""离线校验导出的 KNN 在服务端的预测与训练端一致，并计算保护规则后的覆盖率。"""

import json
from collections import Counter

from app.agent.local_router import CONTEXT, SENSITIVE, decision, load_router

from .build import read
from .router_data import OUT


def main():
    data = load_router()
    rows = list(read(OUT / "features.jsonl"))
    expected = json.loads((OUT / "knn-predictions.json").read_bytes())
    outputs = []
    for row, pred in zip(
        [r for r in rows if r["split"] in ("test", "probe")], expected, strict=True
    ):
        q = row["query"]
        info = decision(data, q, row["vector"])
        if (
            q != pred["query"]
            or pred["intent"] != info["intent"]
            or any(abs(info[k] - pred[k]) > 1e-5 for k in ("confidence", "margin"))
        ):
            raise ValueError(row["group"])
        if row.get("turn") or SENSITIVE.search(q) or CONTEXT.search(q) or len(q) > 100:
            info["reason"] = "sensitive_or_context"
        outputs.append(
            dict(
                group=row["group"],
                query=q,
                split=row["split"],
                label=row.get("label"),
                **info,
            )
        )
    for split in ["test", "probe"]:
        subset = [r for r in outputs if r["split"] == split]
        print(
            split,
            Counter(r["reason"] for r in subset),
            [
                (r["group"], r["label"], r["intent"])
                for r in subset
                if r["reason"] == "accepted"
            ],
        )
    (OUT / "runtime.json").write_text(
        json.dumps(outputs, ensure_ascii=False, indent=2), "utf8"
    )


if __name__ == "__main__":
    main()
