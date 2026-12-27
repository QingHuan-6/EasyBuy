"""固定 FAQ100 的五组对照。先检索，最后读标签计分。"""

import argparse
import json
import math
import re
from collections import Counter, defaultdict
from time import perf_counter

from app.rag import vectors
from scripts.bench.faq100.validate import HERE, read, validate
from scripts.bench.knowledge_eval import snapshot

OUTPUT = HERE / "ablation.jsonl"
N = 10
METHODS = ("dense", "bm25", "hybrid", "dense_ce", "hybrid_ce")


def tokens(s):
    for word in re.findall(r"[\u3400-\u9fff]+|[a-z0-9]+", s.lower()):
        if len(word) > 1 and word[0] >= "\u3400":
            yield from (word[i : i + 2] for i in range(len(word) - 1))
        else:
            yield word


class BM25:
    def __init__(self, docs):
        self.index = defaultdict(list)
        counts = {key: Counter(tokens(doc)) for key, doc in docs.items()}
        avg = sum(sum(c.values()) for c in counts.values()) / len(counts)
        for key, c in counts.items():
            norm = 1.5 * (0.25 + 0.75 * sum(c.values()) / avg)
            for term, freq in c.items():
                self.index[term].append((key, 2.5 * freq / (freq + norm)))
        self.idf = {
            t: math.log((len(docs) + 1) / (len(v) + 0.5)) for t, v in self.index.items()
        }

    def search(self, q):
        scores = Counter()
        for term in dict.fromkeys(tokens(q)):
            for k, w in self.index.get(term, ()):
                scores[k] += self.idf[term] * w
        return [k for k, _ in scores.most_common(80)]


def hybrid(*lists):
    scores = Counter()
    for ids in lists:
        for rank, key in enumerate(ids, 1):
            scores[key] += 1 / (60 + rank)
    return [k for k, _ in scores.most_common(N)]


def dense(q):
    hits = vectors.hits("knowledge", vectors.embed(q), 80)
    if not hits:
        raise RuntimeError("知识向量库没有返回结果")
    return [h["chunk_id"] for h in hits if h["distance"] >= 0.50]


def rerank(q, ids, docs):
    res = vectors.post(
        vectors.GPU + "/api/v1/services/rerank/text-rerank/text-rerank",
        {
            "input": {"query": q, "documents": [docs[k] for k in ids]},
            "parameters": {"top_n": len(ids)},
        },
    )
    order = [r["index"] for r in res["output"]["results"]]
    assert sorted(order) == list(range(len(ids)))
    return [ids[i] for i in order]


def timed(fn, *args):
    t = perf_counter()
    v = fn(*args)
    return v, (perf_counter() - t) * 1000


def collect():
    rows, _ = snapshot()
    docs = {k: r["title"] + "\n" + r["snippet"] for k, r in rows.items()}
    bm = BM25(docs)
    assert int(vectors.vector("knowledge", "collections/get_stats")["rowCount"]) == len(
        rows
    )
    vectors.vector("knowledge", "collections/create")
    # 预热一次，正式测量不缓存向量或精排结果。
    warm = "保修政策"
    rerank(warm, dense(warm)[:N], docs)
    results = []
    for i, x in enumerate(read("queries.jsonl")):
        q = "\n".join([h["content"] for h in x["history"]] + [x["query"]])
        d, td = timed(dense, q)
        b, tb = timed(bm.search, q)
        h, th = timed(hybrid, d, b)
        ranks = dict(dense=d[:N], bm25=b[:N], hybrid=h)
        assert d and h
        ms = dict(dense=td, bm25=tb, hybrid=td + tb + th)
        for name in ("dense", "hybrid") if i % 2 == 0 else ("hybrid", "dense"):
            ranks[name + "_ce"], elapsed = timed(rerank, q, ranks[name], docs)
            ms[name + "_ce"] = ms[name] + elapsed
            ms[name + "_extra"] = elapsed
        results.append(dict(id=x["id"], ranks=ranks, ms=ms))
        if (i + 1) % 20 == 0:
            print("finished", i + 1, flush=True)
    OUTPUT.write_text("".join(json.dumps(x) + "\n" for x in results), encoding="utf8")


def report():
    labels = {x["id"]: x for x in read("labels.jsonl")}
    data = read(OUTPUT.name)
    assert len(data) == 100 and {x["id"] for x in data} == set(labels)
    for x in data:
        y = labels[x["id"]]
        x["kind"] = y["kind"]
        x["rank"] = {
            k: ids.index(y["chunk_id"]) + 1 if y["chunk_id"] in ids else 0
            for k, ids in x["ranks"].items()
        }
        for k in ("dense", "hybrid"):
            assert sorted(x["ranks"][k]) == sorted(x["ranks"][k + "_ce"])
    lines = [
        "# FAQ100 五组检索对照",
        "",
        "Hit 列为命中题数，时间单位为毫秒。dense 使用 BGE-M3，hybrid 为 BM25 与 dense 独立排名的 RRF，ce 为 BGE-Reranker-v2-m3 精排。",
        "",
        "|分组|方案|数量|Hit@1|Hit@5|Hit@10|MRR@10|P50|P95|",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]

    def latency(group, m):
        times = sorted(x["ms"][m] for x in group)
        return [times[math.ceil(len(group) * p) - 1] for p in (0.5, 0.95)]

    for kind in ["全部", *sorted({x["kind"] for x in data})]:
        group = [x for x in data if kind == "全部" or x["kind"] == kind]
        for m in METHODS:
            p = [x["rank"][m] for x in group]
            a, b, c = [sum(0 < i <= k for i in p) for k in (1, 5, 10)]
            mrr = sum(1 / i for i in p if i) / len(p)
            t, u = latency(group, m)
            lines.append(f"|{kind}|{m}|{len(p)}|{a}|{b}|{c}|{mrr:.4f}|{t:.2f}|{u:.2f}|")
    lines += ["", "## 精排前后逐题比较", ""]
    for method in METHODS[:3]:
        lines.append(
            f"- {method} 不足 10 条的查询数为 {sum(len(x['ranks'][method]) < 10 for x in data)}。"
        )
    for m in ("dense", "hybrid"):
        t, u = latency(data, m + "_extra")
        lines.append(f"- {m} 精排额外耗时 P50 {t:.2f} ms，P95 {u:.2f} ms。")
        for k in (1, 5):
            a = {x["id"] for x in data if 0 < x["rank"][m] <= k}
            b = {x["id"] for x in data if 0 < x["rank"][m + "_ce"] <= k}
            lines.append(
                f"  - Hit@{k} 新增 {len(b - a)}，退步 {len(a - b)}。退步题号 {'、'.join(sorted(a - b)) or '无'}。"
            )
    lines += [
        "",
        "## 复现与边界",
        "",
        "100 条改写问题均参与，10 条多轮按换行拼接历史。按唯一目标 chunk_id 评分。992 条片段以标题与正文作为文本。BM25 对连续中文取双字、英文数字取词，k1=1.5，b=0.75。各路最多 80 条，向量相似度下限 0.50。RRF 常数 60。无商品属性筛选。精排只重排前 10 条，不足 10 条按实际数量，不改变 Hit@10。未针对测试集调参。",
        "单并发预热后每题各测一次。向量含本机编码和 Milvus 请求。BM25 在内存中查询，未计建索引耗时。各方案复用同题召回，混合延迟按串行阶段求和，分位数取最近秩。两种精排交替先后执行，包含本机 HTTP 时间。不含 MySQL、LLM、App 网络及首字延迟。",
        "在 backend-python 运行 python -m scripts.bench.faq100.ablation 复核保存的排名和计时。加 --collect 可重新调用本地服务并覆盖本轮结果。",
    ]
    text = "\n".join(lines) + "\n"
    (HERE / "ABLATION.md").write_text(text, encoding="utf8")
    print(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--collect", action="store_true")
    validate()
    if parser.parse_args().collect:
        collect()
    report()
