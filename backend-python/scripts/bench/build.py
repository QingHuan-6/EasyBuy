"""固定上游版本，按 task_type 轮流抽取有价格和图片记录的候选组。"""

import hashlib
import json
import random
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

HOME = Path(__file__).resolve().parents[2] / ".local/bench"
RAW = HOME / "raw"
OUT = HOME / "v1"
SOURCES = {
    "eMCR": ("alibabagroup/eMCR", "4db72e546befae3e076ac589e458a38cfd350bc3"),
    "MIPR": ("leequeue/MIPR", "3a03c3101d493b6e10a3fa3b32bedadede8973ba"),
}
SEED = 20261217


def read(path):
    with path.open(encoding="utf8") as f:
        for line in f:
            yield json.loads(line)


def save(name, rows):
    with (OUT / (name + ".jsonl")).open("w", encoding="utf8", newline="\n") as f:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False, sort_keys=True), file=f)


def valid(path, meta):
    if not path.exists() or path.stat().st_size != meta["size"]:
        return False
    b = path.read_bytes()
    if "lfs" in meta:
        return hashlib.sha256(b).hexdigest() == meta["lfs"]["sha256"]
    return hashlib.sha1(f"blob {len(b)}\0".encode() + b).hexdigest() == meta["blobId"]


client = httpx.Client(
    follow_redirects=True,
    timeout=35,
    limits=httpx.Limits(max_connections=24, max_keepalive_connections=20),
)
pause = threading.Event()


def get(url, path, meta=None):
    path.parent.mkdir(exist_ok=True, parents=True)
    if meta and valid(path, meta):
        return True
    for n in range(5):
        try:
            if pause.is_set():
                time.sleep(30)
            r = client.get(url)
            if r.status_code == 429:
                pause.set()
                time.sleep(max(30, int(r.headers.get("Retry-After", 60))))
                pause.clear()
                continue
            r.raise_for_status()
            tmp = path.with_suffix(".part")
            tmp.write_bytes(r.content)
            if meta and not valid(tmp, meta):
                raise ValueError("digest")
            tmp.replace(path)
            return True
        except Exception as exc:
            if n == 4:
                print("error", path.name, type(exc).__name__, flush=True)
            else:
                time.sleep(2**n)
    return False


def metadata():
    files = {}
    for name, (repo, sha) in SOURCES.items():
        path = RAW / (name + ".json")
        if not path.exists() and not get(
            f"https://huggingface.co/api/datasets/{repo}/revision/{sha}?blobs=true",
            path,
        ):
            raise RuntimeError(name)
        data = json.loads(path.read_bytes())
        assert data["sha"] == sha
        for item in data["siblings"]:
            rel = item["rfilename"]
            url = f"https://huggingface.co/datasets/{repo}/resolve/{sha}/{rel}"
            if rel.endswith(".jsonl"):
                if not get(url, RAW / Path(rel).name, item):
                    raise RuntimeError(rel)
            elif rel.endswith(".jpg"):
                files[name + "/" + Path(rel).name] = (url, item)
    return files


def sample(files):
    rng = random.Random(SEED)
    corpus = {x["item_id"]: x for x in read(RAW / "mipr_corpus.jsonl")}
    queries = {x["idx"]: x for x in read(RAW / "mipr_query.jsonl")}
    labels = list(read(RAW / "mipr_annotation.jsonl"))
    rng.shuffle(labels)
    media = {}
    visual = []
    pool = {}
    for row in labels:
        q = queries[row["idx"]]
        groups = defaultdict(list)
        for x in row["items"]:
            i = x["item_id"]
            if i in corpus and "MIPR/" + i + ".jpg" in files:
                groups[x["final_grade"]].append(i)
        if "MIPR/" + q["image_url"] not in files or not q["query"].strip():
            continue
        counts = {"L1": 2, "L2": 2, "N1": 2, "N2": 4, "N3": 5}
        if any(len(groups[k]) < n for k, n in counts.items()):
            continue
        pairs = [(i, k) for k, n in counts.items() for i in rng.sample(groups[k], n)]
        rng.shuffle(pairs)
        key = "MIPR/" + q["image_url"]
        media[key] = files[key]
        for i, k in pairs:
            image = "MIPR/" + i + ".jpg"
            pool[i] = dict(id=i, title=corpus[i]["title"], image=image)
            media[image] = files[image]
        visual.append(
            dict(
                id="mipr-" + row["idx"],
                split="dev" if len(visual) % 5 == 0 else "test",
                query=q["query"],
                image=key,
                candidates=[i for i, k in pairs],
                grades=dict(pairs),
            )
        )
        if len(visual) == 40:
            break
    assert len(visual) == 40
    # 合并共享候选的查询，按连通分量凑出 8 条开发样本，避免跨集泄漏。
    groups = []
    for r in visual:
        items = set(r["candidates"])
        ids = {r["id"]}
        for other, keys in groups[:]:
            if items & other:
                groups.remove((other, keys))
                items.update(other)
                ids.update(keys)
        groups.append((items, ids))
    options = {0: set()}
    for _, keys in groups:
        for count, seen in list(options.items()):
            if count + len(keys) <= 8:
                options.setdefault(count + len(keys), seen | keys)
    for r in visual:
        r["split"] = "dev" if r["id"] in options[8] else "test"
    save("visual", visual)
    save("visual_products", pool.values())
    print("visual", len(media), flush=True)
    products = {}
    sets = defaultdict(dict)
    types = defaultdict(list)
    for x in read(RAW / "emcr_benchmark.jsonl"):
        i = x["content_id"]
        image = "eMCR/" + (x["doc_image"] or "")
        if (
            image not in files
            or not x["title"]
            or not 0 < float(x["reserve_price"] or 0) < 1e8
        ):
            continue
        products.setdefault(
            i,
            dict(
                id=i,
                title=x["title"],
                brand=x["std_brand_name"] or "",
                category=x["treecate_full_path"],
                shop=x["shop_name"],
                price=float(x["reserve_price"]),
                attributes=json.loads(x["property_kvs"] or "{}"),
                image=image,
                stock=20,
                stock_source="synthetic",
            ),
        )
        sets[x["query"]][i] = int(x["score"])
        if len(sets[x["query"]]) == 1:
            types[x["task_type"]].append(x["query"])
    keys = sorted(types)
    rng.shuffle(keys)
    for k in keys:
        rng.shuffle(types[k])
    used = set()
    chosen = []
    while len(chosen) < 150:
        prev = len(chosen)
        for k in keys:
            while types[k]:
                q = types[k].pop()
                grades = sets[q]
                if set(grades.values()) != {0, 1, 2, 3} or used.intersection(grades):
                    continue
                ids = list(grades)
                rng.shuffle(ids)
                chosen.append(
                    dict(
                        id=f"emcr-{len(chosen) + 1:03}",
                        split="dev" if len(chosen) % 5 == 0 else "test",
                        task=k,
                        query=q,
                        candidates=ids,
                        grades=grades,
                    )
                )
                used.update(ids)
                break
            if len(chosen) == 150:
                break
        if len(chosen) == prev:
            raise ValueError(len(chosen))
    print("text", len(used), len(set(x["task"] for x in chosen)), flush=True)
    used.update(rng.sample(sorted(products.keys() - used), 5000 - len(used)))
    catalog = [products[i] for i in sorted(used)]
    for item in catalog:
        media[item["image"]] = files[item["image"]]
    save("catalog", catalog)
    save("text", chosen)
    save("media", [dict(path=k, url=u, meta=m) for k, (u, m) in media.items()])
    print(len(media), sum(m["size"] for u, m in media.values()))


def download(scope):
    if scope.startswith("item="):
        item = scope[5:]
        for row in read(OUT / "media.jsonl"):
            if row["path"] == "eMCR/" + item + ".jpg":
                path = OUT / "images" / row["path"]
                if not get(row["url"], path, row["meta"]):
                    raise RuntimeError(item)
                print(path)
                return
        raise KeyError(item)
    if scope not in ("all", "MIPR", "eMCR"):
        raise ValueError(scope)
    jobs = [
        x
        for x in read(OUT / "media.jsonl")
        if scope == "all" or x["path"].startswith(scope + "/")
    ]

    def fetch(x):
        return get(x["url"], OUT / "images" / x["path"], x["meta"])

    with ThreadPoolExecutor(10) as workers:
        count = 0
        for n, ok in enumerate(workers.map(fetch, jobs), 1):
            count += int(ok)
            if n % 50 == 0:
                print(n, count, flush=True)
    if count != len(jobs):
        raise RuntimeError(len(jobs) - count)
    print("verified", count)


if __name__ == "__main__":
    import sys

    OUT.mkdir(exist_ok=True, parents=True)
    if len(sys.argv) == 1:
        sample(metadata())
    else:
        download(sys.argv[1])
