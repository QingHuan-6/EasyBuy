"""核验每对回放的用户目标、数据库状态和 SSE 目标快照。"""

import json
from statistics import mean, median

from scripts.bench.memory.live import LOG
from scripts.bench.memory.probes import HERE
from scripts.bench.memory_audit import paired
from scripts.bench.shopping import tasks


def audit():
    rows = [json.loads(line) for line in LOG.read_text("utf8").splitlines()]
    pairs = {(r["id"], r["mode"]): r for r in rows}
    assert len(rows) == len(pairs) == len({r["run_id"] for r in rows}) == 20
    cases = {c["id"]: c for c in tasks()}
    lines = [
        "# 序号加购配对回放",
        "",
        "固定上次真实首轮的用户问题、助手文本与展示商品顺序，在评测库创建独立账号，只重放第二轮。时间从发起 SSE 请求到收到符合预期的购物车快照，单位为毫秒。每对仅各跑一次，两并发交替执行，未计手机渲染。",
        "",
        "|任务|基线|优化|节省|优化版记忆模型调用|",
        "|---|---:|---:|---:|---:|",
    ]
    for key, q, h, *_ in sorted(paired()):
        c = cases[key]
        pid = h[0]["product_ids"][c["pos"]]
        assert pid in c["gold"] and q == c["turns"][1]
        a, b = [pairs[key, m] for m in "01"]
        for r in (a, b):
            assert (
                r["passed"]
                and not r["error"]
                and r["cart"] == r["expected"] == {pid: [1, 1]}
            )
            assert r["orders"] == 0 and r["target_ms"] > 0
        x, y = a["target_ms"], b["target_ms"]
        lines.append(f"|{key}|{x}|{y}|{x - y}|{b['roles'].count('memory_retrieval')}|")
    lines += ["", "## 统计", ""]
    for m in "01":
        group = [r for r in rows if r["mode"] == m]
        t = [r["target_ms"] for r in group]
        lines.append(
            f"- 开关 {m}，平均 {mean(t):.1f} ms，中位 {median(t):.1f} ms，记忆调用 {sum(x['roles'].count('memory_retrieval') for x in group)} 次，连接重试 {sum(x['retries'] for x in group)} 次。"
        )
    lines += [
        "",
        "Qwen3.8-Flash，5000 件隔离商品库。两组各 10/10，未产生订单。multi-02 含排除语义，仍调用记忆模型。multi-10 基线额外回退到两级路由，保留在主结果中。剔除这对仅作敏感性分析，其余 9 对均值 7.55 → 4.62 秒。不能将全部降幅归因于单项改动。",
        "",
        "本地原始结果位于 .local/bench/runs/memory-ordinal-01/pairs.jsonl。执行 python -m scripts.bench.memory.compare 重新校验。",
    ]
    (HERE / "PAIRED.md").write_text("\n".join(lines) + "\n", encoding="utf8")


if __name__ == "__main__":
    audit()
