"""只读本地实验产物。严格区分中间指标、真实 SSE 及复测。"""

import json
from decimal import Decimal
from statistics import mean, median

from .experiment import CASES, HERE, ROOT, score
from .replay import IDS


def read(name):
    return json.loads((ROOT / f"{name}.json").read_text("utf8"))


def receipts(rows):
    return [u for r in rows for u in r["usage"] + r.get("pre_usage", [])]


def main():
    all_rows = []
    lines = [
        "# 记忆 V2 原始评分",
        "",
        "组件读出使用同一提示，每组 8 题。输入 token 仅计最后一次读出，未计上游抽取、摘要、路由。",
        "",
        "|分组|方案|严格通过|平均读出输入 token|错误题|",
        "|---|---|---:|---:|---|",
    ]
    for group, modes in [
        ("s", ["base", "wide", "summary", "dst"]),
        ("l", ["base", "raw", "profile", "dense"]),
        ("n", ["base", "raw", "profile", "dense"]),
    ]:
        for mode in modes:
            rows = []
            for c in CASES:
                if c["id"][0] != group:
                    continue
                x = read(c["id"] + "-" + mode)
                assert (
                    x["ok"] == score(c, x["answer"])
                    and x["mode"] == mode
                    and x["id"] == c["id"]
                )
                rows.append(x)
            assert len(rows) == 8
            all_rows.extend(rows)
            misses = " ".join(r["id"] for r in rows if not r["ok"])
            cost = [
                r["usage"][-1]["prompt_tokens"]
                for r in rows
                if r["usage"] and r.get("read_ms")
            ]
            lines.append(
                f"|{group}|{mode}|{sum(x['ok'] for x in rows)}/8|{mean(cost):.1f}（{len(cost)} 份）|{misses or '—'}|"
            )
    assert len(all_rows) == 96
    lines += [
        "",
        "s 同会话，l 跨会话正例，n 负例。base 的 l/n 无历史。wide 为 12 条原文，summary 为原方案加一次回填摘要，dst 为任务增量。raw 为历史原话，profile 为结构化偏好，dense 在相同偏好上追加 BGE-M3 Top 2。",
        "",
        "## 真实 SSE 回放",
        "",
        "时延为首个非空正文，单位为毫秒。括号内为关键词自动评分，人工复核见结论。",
        "",
        "|题号|原版|回注|只读预热|只读冷启动|",
        "|---|---:|---:|---:|---:|",
    ]
    bymode = {}
    for key in IDS:
        cols = [key]
        for mode in ("base", "new", "readback", "cold"):
            if mode == "cold" and not key.startswith("l"):
                cols.append("—")
                continue
            row = read(f"live-{key}-{mode}")
            assert (
                row["id"] == key
                and row["mode"] == mode
                and not row["error"]
                and not row["cart"]
                and not row["orders"]
            )
            bymode.setdefault(mode, []).append(row)
            all_rows.append(row)
            cols.append(f"{row['first_ms']} ({int(row['ok'])})")
        lines.append("|" + "|".join(cols) + "|")
    lines += [
        "",
        "|方案|自动通过|均值 ms|中位数 ms|前台有回执数 / 角色调用数|已知前台输入 token|",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for mode, rows in bymode.items():
        ms = [r["first_ms"] for r in rows]
        usage = [u for r in rows for u in r["usage"]]
        lines.append(
            f"|{mode}|{sum(r['ok'] for r in rows)}/{len(rows)}|{mean(ms):.0f}|{median(ms):.0f}|{len(usage)}/{sum(len(r['roles']) for r in rows)}|{sum(u['prompt_tokens'] for u in usage)}|"
        )
    dense = [r["rank_ms"] for r in all_rows if r["mode"] == "dense" and r["context"]]
    failed = [json.loads(p.read_text("utf8")) for p in ROOT.glob("network-*.json")]
    usage = receipts(all_rows + failed)
    cost = sum(Decimal(u["cost"].lstrip("¥￥")) for u in usage if u.get("cost"))
    lines += [
        "",
        f"非空 BGE 排序 {len(dense)} 次，中位耗时 {median(dense):.1f} ms，包含查询和事实编码。共记录 {sum(r['retries'] for r in all_rows)} 次调用内重试和 {len(failed)} 次整题网络失败归档。{len(usage)} 份用量回执，含预热。回执 cost 字段合计 ¥{cost}，未回传用量的调用没有估算，不能作为实际账单。",
        "",
        "## 组件逐条输出",
        "",
        "|题号|方案|答案|通过|",
        "|---|---|---|---|",
    ]
    for x in all_rows[:96]:
        lines.append(f"|{x['id']}|{x['mode']}|{x['answer']}|{int(x['ok'])}|")
    (HERE / "RESULTS_V2.md").write_text("\n".join(lines) + "\n", "utf8")


if __name__ == "__main__":
    main()
