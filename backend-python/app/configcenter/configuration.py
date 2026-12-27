"""Mutable local configuration with an opt-in Nacos v1 adapter."""

import asyncio
import json
import logging
import os
import re
import threading
from datetime import datetime

import httpx

from app.core.errors import fail
from app.core.settings import ROOT, cfg
from app.core.values import js, page

path = ROOT / "backend-python/.local/settings.json"
lock = threading.RLock()
nacos = os.getenv("SHOP_NACOS_URL", "").rstrip("/")
group = os.getenv("SHOP_NACOS_GROUP", "XZXG_SHOP_PYTHON")
tenant = os.getenv("SHOP_NACOS_NAMESPACE", "")
remote_prompts = {}
client = httpx.Client(timeout=3, trust_env=False)
for field in ("small_model", "large_model"):
    k = "ai.deepseek." + field
    cfg[k] = dict(
        config_key=k,
        config_value="deepseek-flash",
        value_type="string",
        description="DeepSeek " + field,
        is_secret=False,
        domain="app",
    )
for k in ("ai.qwen.api_key", "embedding.api_key", "image_embedding.api_key"):
    cfg[k] = dict(
        config_key=k,
        config_value="",
        value_type="string",
        description=k,
        is_secret=True,
        domain="infra",
    )


started = datetime.now().astimezone().isoformat()
local_secrets = {
    "milvus.token",
    "embedding.api_key",
    "image_embedding.api_key",
    "minio.access_key",
    "minio.secret_key",
    "retrieval.product.rerank.api_key",
}


def value(key, default=""):
    return cfg.get(key, {}).get("config_value", default)


def secret(k):
    return bool(
        re.search(
            r"(^|[._-])(key|secret|password|token|credential)($|[._-])", k.lower()
        )
    )


def domain(k):
    if k.startswith("retrieval."):
        return "rag"
    if k.startswith(("vector.", "milvus.", "embedding.", "image_embedding.")):
        return "infra"
    return "app"


def validate(k, item):
    value = item["config_value"]
    if not isinstance(value, str):
        fail()
    if item["value_type"] == "bool" and value not in ("true", "false"):
        fail()
    if item["value_type"] == "int":
        num = int(value)
        if num < 0 or num > 2**31 - 1:
            fail()
    if item["value_type"] == "float":
        if not -1e6 < float(value) < 1e6:
            fail()
    if k == "risk.rules_json":
        rules = json.loads(value)
        if not isinstance(rules, list):
            fail()
        for rule in rules:
            if not isinstance(rule, dict):
                fail()
            if rule.get("pattern"):
                try:
                    re.compile(rule["pattern"])
                except re.error:
                    fail()


def params(part):
    data = dict(group=group, dataId="xzxg-shop-" + part + "-config.json")
    if tenant:
        data["tenant"] = tenant
    return data


def publish(part, document):
    if not nacos:
        return
    response = client.post(
        nacos + "/nacos/v1/cs/configs",
        data=dict(params(part), type="json", content=js(document)),
    )
    if response.raise_for_status().text.strip() != "true":
        fail("publish_failed", "配置中心发布失败", 502)


def apply(items):
    changed = {}
    for item in items:
        k = item["config_key"]
        if secret(k) or item.get("is_secret") or cfg.get(k, {}).get("is_secret"):
            continue
        merged = {**cfg.get(k, {}), **item}
        validate(k, merged)
        changed[k] = merged
    cfg.update(changed)


def restore():
    if path.exists():
        apply(json.loads(path.read_text("utf8"))["configs"])


def refresh():
    if not nacos:
        return
    with lock:
        for part in ("app", "rag", "infra", "prompt"):
            r = client.get(nacos + "/nacos/v1/cs/configs", params=params(part))
            if r.status_code == 404:
                continue
            doc = r.raise_for_status().json()
            if part == "prompt":
                prompts = {
                    x["prompt_key"].removeprefix("agent.prompt."): x["content"]
                    for x in doc.get("prompts", [])
                    if x.get("status", "active") in ("active", "published")
                }
                remote_prompts.clear()
                remote_prompts.update(prompts)
            else:
                apply(doc.get("configs", []))


async def watch():
    while nacos:
        try:
            await asyncio.to_thread(refresh)
        except Exception as e:
            logging.warning("Using last valid config (%s)", type(e).__name__)
        await asyncio.sleep(max(2, int(value("agent.config_refresh_seconds", "15"))))


def configs(key, b, q):
    def mask(item):
        result = dict(item, updated_at=item.get("updated_at", started))
        if item["is_secret"] and (
            item["config_value"] or item["config_key"] in local_secrets
        ):
            result["config_value"] = "******"
        return result

    with lock:
        if not key:
            return page(
                [
                    mask(cfg[k])
                    for k in sorted(cfg)
                    if not k.startswith("agent.prompt.")
                ],
                q,
            )
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", key):
            fail()
        old = cfg.get(key, {})
        if secret(key) or old.get("is_secret") or b.get("is_secret"):
            if old and b.get("value") == "******":
                return mask(old)
            fail("protected_config", "请通过环境变量配置密钥", 403)
        item = dict(
            config_key=key,
            config_value=b.get("value", b.get("config_value", "")),
            value_type=old.get("value_type") or b.get("value_type") or "string",
            description=b.get("description", old.get("description", "")),
            domain=domain(key),
            is_secret=False,
            updated_at=datetime.now().astimezone().isoformat(),
        )
        validate(key, item)
        editable = [
            v
            for k, v in dict(cfg, **{key: item}).items()
            if not v["is_secret"] and not secret(k)
        ]
        publish(
            item["domain"],
            dict(configs=[x for x in editable if x["domain"] == item["domain"]]),
        )
        path.parent.mkdir(exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(
            js(dict(configs=[x for x in editable if x.get("updated_at")])), "utf8"
        )
        temp.replace(path)
        cfg[key] = item
        return item
