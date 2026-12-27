"""仅调用一次模型决策，不执行工具。每例各组打乱顺序，避免按时间分组。"""

import asyncio
import json
import random
import statistics

import httpx

from app.agent.model import react_stream, system
from app.agent.prompts.cart import cart_prompt
from app.core.settings import defaults
from app.llm import Model

from .build import HOME, read

root = HOME / "runs/qwen4-protocol-v2"
out = HOME / "runs/cart-prompt"
cases = [
    x
    for x in json.loads((root / "cart_audit.json").read_bytes())
    if x["version"].endswith("v2")
]
p = {
    k.removeprefix("agent.prompt."): v["content"]
    for k, v in defaults["prompts"].items()
}
policy = json.loads(p["intent_tool_policy"])["cart_service"]
allowed = set(policy["tools"] + policy["skills"]) - set(policy["disabled"])


async def score(s):
    async def source():
        yield s

    parts = [x async for x in react_stream(source(), allowed=allowed)]
    if not parts or isinstance(parts[0], str):
        return "final"
    return parts[0].get("tool", "other")


async def main():
    if Model().name != "qwen4-35b-a3b":
        raise ValueError("该实验复用 Qwen4 历史基线，请设置 SHOP_DMX_MODEL=qwen4-35b-a3b")
    assert len(cases) == 10
    assert system(p, dict(intent="cart_service", route="non_guide"), policy) == (
        root / "cart_prompt.txt"
    ).read_text("utf8")
    out.mkdir(exist_ok=True)
    path = out / "results.jsonl"
    rows = list(read(path)) if path.exists() else []
    done = {(r["case"], r["group"]) for r in rows}
    sem = asyncio.Semaphore(4)

    async def trial(x, g):
        async with sem:
            frames = []
            prompt = cart_prompt(policy, g)
            model = Model(on_usage=lambda role, name, u: frames.append(u))
            assert model.provider == "dmxapi"
            for retry in range(4):
                try:
                    s = "".join(
                        [
                            t
                            async for t in model.chunks(
                                [
                                    dict(role="system", content=prompt),
                                    dict(role="user", content=x["query"]),
                                ],
                                "react_non_guide",
                            )
                        ]
                    )
                    break
                except httpx.TransportError:
                    if retry == 3:
                        raise
                    await asyncio.sleep(2**retry)
            row = dict(
                case=x["case"],
                group=g,
                raw=s,
                action=await score(s),
                usage=frames,
                retries=retry,
            )
            with path.open("a", encoding="utf8") as f:
                print(json.dumps(row, ensure_ascii=False), file=f)
            rows.append(row)
            print(x["case"], g, row["action"], flush=True)

    jobs = [
        (x, g) for x in cases for g in ("p1", "p2", "p3") if (x["case"], g) not in done
    ]
    random.Random(42).shuffle(jobs)
    await asyncio.gather(*(trial(x, g) for x, g in jobs))
    assert len(rows) == 30
    for x in cases:
        rows.append(
            dict(
                case=x["case"],
                group="p0",
                action=await score(x["first_output"]),
                usage=[],
            )
        )
    stats = {}
    for g in ("p0", "p1", "p2", "p3"):
        sub = [r for r in rows if r["group"] == g]
        actions = [r["action"] for r in sub]
        inputs = [u["prompt_tokens"] for r in sub for u in r["usage"]]
        stats[g] = dict(
            correct=actions.count("get_cart"),
            early=actions.count("final"),
            invalid=actions.count("invalid_protocol"),
            tokens=statistics.mean(inputs) if inputs else None,
        )
    print(stats)
    (out / "summary.json").write_text(json.dumps(stats, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
