"""阶段 4：评测集自动生成 → 自动质检 → 人工审核 → 入库（开发集）。

流程（backend-python 目录，需模型环境变量）：
  1) 生成与质检：.\scripts\eval\run_gen.ps1 -Name gen-knowledge-01 -N 30 -Sample 20
     产出 quality/agent_eval/dev/<name>/candidates.jsonl + review.csv
  2) 人工审核：在 review.csv 的 decision 列填 approved / rejected（可写 note）
  3) 入库：python -X utf8 -m scripts.eval.gen_eval finalize --name gen-knowledge-01
     产出 queries.jsonl / labels.jsonl / cases.jsonl / manifest.json / report.md（只收 approved）

质检四项：有效率、重复率、与保留集重叠率、人工抽检通过率；新样本只进开发集，不动测试集。
"""

import argparse
import asyncio
import csv
import hashlib
import json
import os
import random
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVAL_ROOT = ROOT.parent / "quality/agent_eval"
DEV = EVAL_ROOT / "dev"

PROMPT = (
    "你是电商平台的普通用户，请根据下面的商品资料，提出一个真实、口语化的提问。\n"
    "要求：\n"
    "1. 只问一个具体问题，问题必须能由资料内容回答；\n"
    "2. 长度 5–60 个字，像真实用户说话，不要写成书面标题；\n"
    "3. 不要照抄资料原句或标题；\n"
    "4. 不要出现 chunk_id、商品ID、p_ 开头的编号；\n"
    '只输出 JSON：{"query":"你的提问"}'
)


def read_jsonl(path):
    return [
        json.loads(line)
        for line in Path(path).read_text("utf8").splitlines()
        if line.strip()
    ]


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf8"
    )


def norm(text):
    return re.sub(r"[\s，,。.！!？?、；;：:（）()\"'“”‘’]", "", text or "").lower()


def ngrams(text, n=3):
    t = norm(text)
    return {t[i : i + n] for i in range(max(0, len(t) - n + 1))}


def jaccard(a, b, n=3):
    sa, sb = ngrams(a, n), ngrams(b, n)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def reserved_texts():
    texts = []
    faq = ROOT / "scripts/bench/faq100/queries.jsonl"
    if faq.exists():
        texts.extend(r["query"] for r in read_jsonl(faq))
    for p in (ROOT.parent / "quality/data/eval").glob("*.jsonl"):
        for r in read_jsonl(p):
            q = r.get("query") or r.get("userInput")
            if isinstance(q, str):
                texts.append(q)
    bench = ROOT / ".local/bench/v1/text.jsonl"
    if bench.exists():
        texts.extend(r["query"] for r in read_jsonl(bench))
    return texts


def reserved_overlap(query, reserved):
    nq = norm(query)
    for q in reserved:
        if norm(q) == nq or jaccard(query, q) >= 0.8:
            return True
    return False


def fetch_chunks():
    os.environ.setdefault("SHOP_DB", "xzxg_python_test")
    from app.store.mysql import db

    with db() as d:
        rows = d.all(
            "select chunk_id,title,snippet,source from knowledge_chunks "
            "where char_length(snippet) between 40 and 600 order by chunk_id"
        )
    return rows


async def generate(name, n, sample, seed, concurrency=4):
    os.environ.setdefault("SHOP_LLM_PROVIDER", "dmxapi")
    os.environ.setdefault("SHOP_DB", "xzxg_python_test")
    from app.llm import Model

    model = Model()
    if not model.enabled:
        raise RuntimeError("缺少模型配置：需要 SHOP_LLM_PROVIDER=dmxapi 与 DMXAPI_API_KEY")
    chunks = fetch_chunks()
    rng = random.Random(seed)
    picked = rng.sample(chunks, min(n, len(chunks)))
    sem = asyncio.Semaphore(concurrency)
    reserved = reserved_texts()

    async def one(idx, chunk):
        async with sem:
            source = f"{chunk['title']}\n{chunk['snippet']}"
            msgs = [
                dict(role="system", content=PROMPT),
                dict(role="user", content="商品资料：\n" + source[:600]),
            ]
            query = ""
            for attempt in range(2):
                try:
                    raw = "".join(
                        [x async for x in model.chunks(msgs, "eval_gen", temperature=0.8)]
                    )
                    m = re.search(r"\{.*\}", raw, re.S)
                    obj = json.loads(m.group(0) if m else raw)
                    query = str(obj.get("query", "")).strip()
                    break
                except Exception:
                    await asyncio.sleep(1)
            return dict(
                id=f"genk-{idx:03d}",
                query=query,
                chunk_id=chunk["chunk_id"],
                source=chunk["source"],
                title=chunk["title"],
                snippet=chunk["snippet"],
            )

    rows = await asyncio.gather(*(one(i + 1, c) for i, c in enumerate(picked)))
    for r in rows:
        q = r["query"]
        text = r["title"] + r["snippet"]
        reasons = []
        if not (5 <= len(q) <= 60):
            reasons.append("length")
        if re.search(r"(p_[a-z0-9_]+|ck_|chunk_id|商品ID)", q, re.I):
            reasons.append("id_leak")
        if q and (norm(q) in norm(text) or jaccard(q, r["title"]) >= 0.5):
            reasons.append("copy_source")
        if not any(q[i : i + 2] in text for i in range(max(0, len(q) - 1))):
            reasons.append("no_evidence_overlap")
        r["reasons"] = reasons
        r["valid"] = not reasons
    valid = [r for r in rows if r["valid"]]
    # 重复率（生成集内部近重）
    seen = []
    for r in valid:
        dup = any(norm(r["query"]) == norm(s["query"]) or jaccard(r["query"], s["query"]) >= 0.8 for s in seen)
        r["duplicate"] = dup
        if not dup:
            seen.append(r)
    for r in valid:
        r["reserved_overlap"] = reserved_overlap(r["query"], reserved)
    final_valid = [r for r in valid if not r["duplicate"] and not r["reserved_overlap"]]

    out = DEV / name
    out.mkdir(parents=True, exist_ok=True)
    write_jsonl(out / "candidates.jsonl", rows)
    sample_rows = final_valid[:sample] if len(final_valid) >= sample else final_valid
    with (out / "review.csv").open("w", encoding="utf8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "query", "source_title", "decision", "reviewer", "note"])
        for r in sample_rows:
            w.writerow([r["id"], r["query"], r["title"][:40], "", "", ""])
    meta = dict(
        name=name,
        seed=seed,
        n=len(rows),
        valid=len(valid),
        valid_rate=round(len(valid) / len(rows), 4) if rows else None,
        duplicate=sum(r.get("duplicate", False) for r in valid),
        duplicate_rate=round(sum(r.get("duplicate", False) for r in valid) / len(valid), 4) if valid else None,
        reserved_overlap=sum(r.get("reserved_overlap", False) for r in valid),
        overlap_rate=round(sum(r.get("reserved_overlap", False) for r in valid) / len(valid), 4) if valid else None,
        review_sample=len(sample_rows),
        prompt_sha=hashlib.sha256(PROMPT.encode()).hexdigest()[:12],
        created_at=time.strftime("%Y-%m-%d %H:%M:%S"),
    )
    (out / "gen_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf8")
    return meta


def finalize(name):
    out = DEV / name
    candidates = {r["id"]: r for r in read_jsonl(out / "candidates.jsonl")}
    meta = json.loads((out / "gen_meta.json").read_text("utf8"))
    with (out / "review.csv").open(encoding="utf8", newline="") as f:
        review = list(csv.DictReader(f))
    approved = [r for r in review if (r.get("decision") or "").strip() == "approved"]
    rejected = [r for r in review if (r.get("decision") or "").strip() == "rejected"]
    pending = [r for r in review if (r.get("decision") or "").strip() not in ("approved", "rejected")]
    if pending:
        raise SystemExit(f"{len(pending)} 条审核未填 decision")
    queries, labels, cases = [], [], []
    for r in approved:
        c = candidates[r["id"]]
        queries.append(dict(id=c["id"], query=c["query"], history=[]))
        labels.append(
            dict(
                id=c["id"],
                kind="generated",
                product_id=c["source"],
                chunk_id=c["chunk_id"],
                reference_answer=c["snippet"],
                source_title=c["title"],
            )
        )
        cases.append(
            dict(
                id=c["id"],
                sceneCode="generated",
                sceneName="自动生成知识问答",
                datasetType="knowledge_qa",
                evalMode="E2E_REAL",
                userInput=c["query"],
                conversationChain=None,
                expected={"knowledge": [c["chunk_id"]]},
                meta={
                    "product_id": c["source"],
                    "reference_answer": c["snippet"],
                    "source_title": c["title"],
                    "generated": True,
                    "origin": f"dev/{name}",
                },
                source=f"quality/agent_eval/dev/{name}",
            )
        )
    write_jsonl(out / "queries.jsonl", queries)
    write_jsonl(out / "labels.jsonl", labels)
    write_jsonl(out / "cases.jsonl", cases)
    manifest = dict(
        name=name,
        version=1,
        generator="dmxapi qwen3.8-flash",
        prompt_sha=meta.get("prompt_sha"),
        seed=meta.get("seed"),
        source_db="xzxg_python_test.knowledge_chunks",
        created_at=meta.get("created_at"),
        split="dev",
        counts=dict(
            generated=meta["n"],
            valid=meta["valid"],
            duplicate=meta["duplicate"],
            reserved_overlap=meta["reserved_overlap"],
            reviewed=len(review),
            approved=len(approved),
            rejected=len(rejected),
        ),
        rates=dict(
            valid_rate=meta["valid_rate"],
            duplicate_rate=meta["duplicate_rate"],
            overlap_rate=meta["overlap_rate"],
            approval_rate=round(len(approved) / len(review), 4) if review else None,
        ),
        filters=dict(length="5-60", near_dup_jaccard=">=0.8", copy_source="query in source or jaccard(query,title)>=0.5"),
    )
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), "utf8")
    lines = [
        f"# 自动生成评测集报告 · {name}",
        "",
        f"来源：`xzxg_python_test.knowledge_chunks`，生成模型 qwen3.8-flash，seed {meta['seed']}，prompt sha `{meta['prompt_sha']}`。",
        "",
        "| 指标 | 数值 |",
        "|---|---:|",
        f"| 生成条数 | {meta['n']} |",
        f"| 有效率 | {meta['valid']}/{meta['n']} = {meta['valid_rate']:.1%} |",
        f"| 重复率 | {meta['duplicate']}/{meta['valid']} = {meta['duplicate_rate']:.1%} |",
        f"| 与保留集重叠率 | {meta['reserved_overlap']}/{meta['valid']} = {meta['overlap_rate']:.1%} |",
        f"| 人工抽检通过率 | {len(approved)}/{len(review)} = {(len(approved)/len(review) if review else 0):.1%} |",
        "",
        "人工审核明细见 `review.csv`；只有 approved 进入 `queries.jsonl` / `labels.jsonl` / `cases.jsonl`（开发集，不动既有测试集）。",
    ]
    (out / "report.md").write_text("\n".join(lines) + "\n", "utf8")
    return manifest


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--name", required=True)
    g.add_argument("--n", type=int, default=30)
    g.add_argument("--sample", type=int, default=20)
    g.add_argument("--seed", type=int, default=20261227)
    g.add_argument("--concurrency", type=int, default=4)
    f = sub.add_parser("finalize")
    f.add_argument("--name", required=True)
    args = ap.parse_args()
    if args.cmd == "generate":
        meta = asyncio.run(generate(args.name, args.n, args.sample, args.seed, args.concurrency))
        print(json.dumps(meta, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(finalize(args.name), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
