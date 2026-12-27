import json
from datetime import datetime

from app.configcenter import configuration
from app.core.errors import fail, require
from app.core.settings import defaults
from app.core.values import page, public, uid
from app.store.mysql import db


def seed_prompts():
    with db() as d:
        seen = {
            r["prompt_key"]
            for r in d.all("select distinct prompt_key from agent_prompts")
        }
        for key, item in defaults["prompts"].items():
            if key in seen:
                continue
            now = datetime.now()
            d.insert(
                "agent_prompts",
                prompt_id=uid("prm"),
                prompt_key=key,
                title=item.get("title") or key,
                content=item["content"],
                status="active",
                version=1,
                description=item.get("description", ""),
                created_by="system",
                created_at=now,
                updated_at=now,
                published_at=now,
            )


def prompts(d, path, method, b, q, aid):
    rows = d.all("select * from agent_prompts order by version")
    latest = {
        k: dict(v, prompt_key=k, version=0, status="active", prompt_id=k)
        for k, v in defaults["prompts"].items()
    }
    for row in rows:
        latest[row["prompt_key"]] = public(row)
    if method == "GET":
        records = d.all(
            "select record_id,prompt_id,prompt_key,version,published_by,nacos_data_id publish_target,created_at from agent_prompt_publish_records order by created_at desc limit 20"
        )
        return dict(
            page([latest[k] for k in sorted(latest)], q),
            publish_records=list(map(public, records)),
        )
    key, _, action = path.partition("/")
    old = require(latest.get(key))
    now = datetime.now()
    if method == "PATCH" and not action:
        content = require(b.get("content"), "empty_prompt", "请输入提示词", 400)
        if key == "agent.prompt.intent_tool_policy":
            if not isinstance(json.loads(content), dict):
                fail()
        p = dict(
            prompt_id=uid("pr"),
            prompt_key=key,
            title=b.get("title") or old["title"],
            content=content,
            description=b.get("description", ""),
            created_by=aid,
            status="draft",
            version=old["version"] + 1,
            updated_at=now,
            created_at=now,
        )
        d.insert("agent_prompts", **p)
        return public(p)
    if action != "publish" or method != "POST":
        fail()
    d.run(
        "update agent_prompts set status='archived' where prompt_key=%s and status in ('active','published')",
        key,
    )
    require(
        d.run(
            "update agent_prompts set status='active',published_at=now() where prompt_id=%s ",
            old["prompt_id"],
        )
    )
    rec = dict(
        record_id=uid("pub"),
        prompt_key=key,
        prompt_id=old["prompt_id"],
        version=old["version"],
        published_by=aid,
        created_at=now,
    )
    target = "database"
    if configuration.nacos:
        published = list(
            map(public, d.all("select * from agent_prompts where status='active'"))
        )
        configuration.publish("prompt", dict(prompts=published))
        configuration.remote_prompts[key.removeprefix("agent.prompt.")] = old["content"]
        target = configuration.params("prompt")["dataId"]
    d.insert("agent_prompt_publish_records", **rec, nacos_data_id=target)
    return dict(
        prompt=dict(old, status="active", published_at=now),
        record=public(dict(rec, publish_target=target)),
    )
