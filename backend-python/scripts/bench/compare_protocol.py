"""对相同任务按 ID 配对。只统计最终有效尝试，另由 report 统计重试开销。"""

import json
from collections import Counter

from .build import HOME, read
from .compare_models import inspect


def compare():
    old = HOME / "runs/qwen4-dmx-json-v1"
    new = HOME / "runs/qwen4-protocol-v2"
    assert json.loads((old / "tasks.json").read_bytes()) == json.loads(
        (new / "tasks.json").read_bytes()
    )
    a, v1 = inspect(old)
    b, v2 = inspect(new)
    stages = [
        x for x in read(new / "events.jsonl") if x["stage"].startswith("react.step.")
    ]
    assert stages and all(x["meta"].get("protocol") == "safe_v2" for x in stages)
    modes = Counter(
        x["meta"].get(
            "parse_mode", "stream" if x["meta"].get("streamed") else "interrupted"
        )
        for x in stages
    )
    assert modes["rejected"] == v2["invalid_protocol"]
    result = dict(
        v1=v1, v2=v2, parse_modes=modes, gains=sorted(b - a), regressions=sorted(a - b)
    )
    (new / "comparison.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf8"
    )
    print(result)


if __name__ == "__main__":
    compare()
