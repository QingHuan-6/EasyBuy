"""独立 MIPR 图片向量缓存，可断点续跑，不把评测图片写入商城集合。"""

import json
import math

from app.rag import indexing

from .build import OUT, read, valid


def main():
    indexing.DATA = OUT / "images"
    cache = OUT / "qwen3-vl-2b-512"
    cache.mkdir(exist_ok=True)
    count = 0
    for row in read(OUT / "media.jsonl"):
        path = row["path"]
        if not path.startswith("MIPR/"):
            continue
        if not valid(indexing.DATA / path, row["meta"]):
            raise ValueError(path)
        target = cache / (path.split("/")[-1] + ".json")
        if not target.exists():
            vector = indexing.image_vector(
                "/api/v1/assets/ecommerce_agent_dataset/" + path
            )
            tmp = target.with_suffix(".part")
            tmp.write_text(json.dumps(vector))
            tmp.replace(target)
        vec = json.loads(target.read_bytes())
        assert len(vec) == 512 and all(map(math.isfinite, vec)) and any(vec)
        count += 1
        if count % 50 == 0:
            print(count, flush=True)
    print("verified", count)


if __name__ == "__main__":
    main()
