"""免训练路由离线评测。仅使用既有 BGE-M3 缓存，不调用模型服务或执行工具。"""

import json
import re
from collections import Counter
from pathlib import Path
from runpy import run_path

import numpy as np

ROOT = Path(__file__).resolve().parents[2] / ".local"
GUIDE = run_path(str(ROOT.parent / "app/agent/prompts/routing.py"))["GUIDE"]
OUT = ROOT / "bench/router-comparison"
# vLLM Keyword Signal + Priority 的商城配置，按先后顺序选第一个满足的规则。
# 关键词来自商城意图定义和已有业务动作，不是上游预置电商规则。
RULES = [
    ("navigation_service", "打开|跳转|入口|进入.{0,5}页面|带我去"),
    ("after_sales_service", "售后|退款|退货|换货|投诉|保修|发票|开票|客服"),
    ("review_service", "好评|差评|评价|口碑|晒单|评分"),
    ("order_service", "订单|物流|快递|发货|取件|复购|收货|付款|支付|下单|结账|结算"),
    ("cart_service", "购物车|车里|加购|勾选|放车|放进车|放到车|改成.{0,4}件"),
    ("coupon_service", "优惠|领券|满减|红包|折扣|卡券|促销|凑单"),
    ("account_service", "登录|注册|账号|手机号|地址|个人资料|会员等级"),
    ("compare_decide", "比较|对比|区别|哪个好|哪个更|怎么选|二选一|差别"),
    ("outfit_styling", "怎么搭|搭配|穿搭|怎么配|造型"),
    ("scene_solution", "清单|必备|装备|备齐|准备哪些|置办|采购方案"),
    (
        "category_shop_complex",
        "预算|以内|不超过|不超|封顶|上限|换一批|下一页|[0-9]+块|[0-9]+元",
    ),
    ("product_deep", "参数|用法|怎么用|规格|续航|功能|支持.{1,6}吗"),
    ("category_shop_brand", "品牌|旗舰店|官方店|专卖店"),
    ("category_shop_no_brand", "推荐|找个|找一|挑一|挑个|想买|有哪些"),
    ("open_explore", "随便逛|逛逛|好物|灵感|礼物|有意思"),
    ("chitchat", "你好|谢谢|晚安|你是谁|早上好"),
    ("unsupported", "无意义|写代码|天气预报"),
]
# 不将“别下单”误当作订单信号。OR 组与 NOR 组取 AND。
NOR = {
    "order_service": "先不结算|不要下单|别下单|别结算|不要结算|只结算|取消勾选|先不买"
}
KEYWORDS = [
    (k, re.compile(p, re.I), re.compile(NOR[k]) if k in NOR else None) for k, p in RULES
]


def keyword_signals(q):
    return [
        name
        for name, yes, no in KEYWORDS
        if yes.search(q) and not (no and no.search(q))
    ]


def similarities(refs, queries):
    def unit(rows):
        x = np.array([r["vector"] for r in rows])
        return x / np.linalg.norm(x, axis=1, keepdims=True)

    return unit(queries) @ unit(refs).T


def aurelio(scores, labels, aggregation="mean"):
    # IndexedRouter 默认取全局 5 个最接近的示例，再按路由对命中分数求均值。
    hits = np.argsort(-scores)[:5]
    means = {
        k: float(getattr(scores[hits][labels[hits] == k], aggregation)())
        for k in sorted(set(labels[hits]))
    }
    best = max(means, key=means.get)
    return best, means[best]


def embedding_signals(scores, labels, threshold):
    # v0.1 教程的 any 规则。超过阈值即命中，多个信号按同一份商城优先级表选择。
    matched = set(labels[scores >= threshold])
    return [name for name, _ in RULES if name in matched]


def summarize(rows, key):
    accepted = [r for r in rows if r[key]]
    counts = dict(
        total=len(rows), accepted=len(accepted), fallback=len(rows) - len(accepted)
    )
    if rows[0]["split"] != "probe":
        counts["correct"] = sum(r[key] == r["label"] for r in accepted)
        counts["wrong"] = len(accepted) - counts["correct"]
    else:
        for name, cart in (("cart", True), ("guide", False)):
            subset = [
                r
                for r in accepted
                if bool(r["group"].startswith("cart") or r["turn"]) == cart
            ]
            counts[name + "_accepted"] = len(subset)
            counts[name + "_correct"] = sum(
                (r[key] == "cart_service" if cart else r[key] in GUIDE) for r in subset
            )
        counts["intents"] = dict(Counter(r[key] for r in accepted))
        counts["cart_domain_on_shopping"] = sum(
            r[key] == "cart_service"
            and not r["group"].startswith("cart")
            and not r["turn"]
            for r in accepted
        )
    return counts


def main():
    data = [
        json.loads(x)
        for x in (ROOT / "bench/local-router-v1/features.jsonl")
        .read_text("utf8")
        .splitlines()
    ]
    refs = [r for r in data if r["split"] == "train"]
    queries = [r for r in data if r["split"] in ("valid", "test", "probe")]
    assert not {r["query"] for r in refs} & {r["query"] for r in queries}
    assert not {r["family"] for r in refs} & {
        r["family"] for r in queries if r["split"] != "probe"
    }
    labels = np.array([r["label"] for r in refs])
    assert set(labels) == {k for k, _ in RULES}
    rows = []
    for r, s in zip(queries, similarities(refs, queries), strict=True):
        name, score = aurelio(s, labels)
        hits = keyword_signals(r["query"])
        row = dict(
            split=r["split"],
            query=r["query"],
            group=r["group"],
            turn=r.get("turn", 0),
            label=r.get("label"),
            aurelio=name,
            score=score,
            vsr_keyword=next(iter(hits), None),
            keyword_hits=hits,
        )
        for agg in ("max", "sum"):
            row["aurelio_" + agg] = aurelio(s, labels, agg)[0]
        for threshold in (0.70, 0.75, 0.80, 0.85):
            anchors = embedding_signals(s, labels, threshold)
            row[f"aurelio_{threshold}"] = name if score >= threshold else None
            row[f"vsr_any_{threshold}"] = next(iter(anchors), None)
        rows.append(row)
    keys = ["aurelio", "aurelio_max", "aurelio_sum", "vsr_keyword"] + [
        f"{name}_{t}"
        for t in (0.70, 0.75, 0.80, 0.85)
        for name in ("aurelio", "vsr_any")
    ]
    report = {
        key: {
            split: summarize([r for r in rows if r["split"] == split], key)
            for split in ("valid", "test", "probe")
        }
        for key in keys
    }
    OUT.mkdir(exist_ok=True)
    for file, content in (("summary", report), ("predictions", rows)):
        (OUT / (file + ".json")).write_text(
            json.dumps(content, indent=2, ensure_ascii=False), "utf8"
        )
    for key, m in report.items():
        print(key, m["test"], m["probe"]["accepted"])
    if (ROOT / "upstream/aurelio/semantic_router/routers/indexed.py").exists():
        from .upstream_aurelio import replay

        for key, official in replay(ROOT / "upstream/aurelio", refs, queries).items():
            assert official == [r[key] for r in rows]
            print(key, "IndexedRouter parity", len(official))


if __name__ == "__main__":
    main()
