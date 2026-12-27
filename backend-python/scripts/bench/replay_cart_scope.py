"""离线复核购物车写权限。只看原始请求和历史卡片，不请求模型或执行交易。"""

import json

from app.agent.memory import resolve_ids
from app.agent.policy import ToolPolicy

from .build import HOME, read


def replay(rows, events):
    calls = {}
    for event in events:
        if event["stage"] == "tools" and event["event_type"] in {
            "add_cart_item",
            "update_cart_item",
            "delete_cart_item",
        }:
            calls.setdefault(event["run"], []).append(event)
    changes = []
    count = 0
    for row in rows:
        history = []
        for turn in row["turns"]:
            query = turn["query"]
            policy = ToolPolicy(query)
            ids = resolve_ids(query, history)
            for event in calls.get(turn["run_id"], []):
                count += 1
                name = event["event_type"]
                meta = event["meta"]
                try:
                    policy.check(name, meta["arguments"], ids)
                    allowed = True
                except ValueError:
                    allowed = False
                # 历史业务失败不等于原策略拒绝，避免把库存等错误算作放宽授权。
                if not meta["ok"] and meta.get("message") not in (
                    "缺少当前操作授权或操作重复",
                    "缺少当前操作授权",
                    "操作重复",
                    "请先确认商品",
                ):
                    raise ValueError(f"需人工核对历史工具失败 {row['id']}")
                if allowed != meta["ok"]:
                    changes.append(
                        dict(
                            case=row["id"],
                            tool=name,
                            arguments=meta["arguments"],
                            allowed=allowed,
                        )
                    )
            history.insert(
                0,
                dict(
                    user_query=query,
                    final_answer=turn["text"],
                    product_ids=turn["cards"],
                ),
            )
    return dict(checked=count, changes=changes)


if __name__ == "__main__":
    root = HOME / "runs/qwen38-flash-cart-p3"
    print(
        json.dumps(
            replay(read(root / "final.jsonl"), read(root / "events.jsonl")),
            ensure_ascii=False,
            indent=2,
        )
    )
