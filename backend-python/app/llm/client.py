import json
import os
import re

import httpx

from app.core.settings import DMX_MODEL, cfg

from .observability import STAGES, llm_call


def parse(s):
    return json.loads(
        re.sub(
            r"^" + chr(96) * 3 + r"(?:json)?\s*|" + chr(96) * 3 + "$", "", s.strip()
        ).strip()
    )


class Model:
    def __init__(self, *, on_usage=None):
        self.on_usage = on_usage
        self.provider = os.getenv("SHOP_LLM_PROVIDER", "deepseek")
        # 服务商与凭据绑定，禁止把其他服务的密钥发往中转站。
        if self.provider == "dmxapi":
            self.url = "https://www.dmxapi.cn/v1/chat/completions"
            self.key = os.getenv("DMXAPI_API_KEY", "")
            self.name = DMX_MODEL
        elif self.provider == "deepseek":
            self.url = "https://api.deepseek.com/chat/completions"
            self.key = os.getenv("DEEPSEEK_API_KEY", "")
            self.name = os.getenv("SHOP_MODEL", "deepseek-flash")
        else:
            raise ValueError("Unknown SHOP_LLM_PROVIDER")
        self.enabled = bool(self.key) and cfg["ai.enabled"]["config_value"] == "true"

    def model_for(self, role):
        if self.provider == "dmxapi":
            return self.name
        return os.getenv("SHOP_MODEL") or cfg.get("ai.model." + role, {}).get(
            "config_value", self.name
        )

    async def chunks(self, messages, role, *, temperature=0.1):
        if not self.enabled:
            raise RuntimeError("Missing model credential")
        model = self.model_for(role)
        body = dict(
            messages=messages,
            model=model,
            stream=True,
            temperature=temperature,
            thinking={
                "type": "enabled"
                if cfg["ai.enable_thinking"]["config_value"] == "true"
                else "disabled"
            },
        )
        if self.provider == "dmxapi":
            body.pop("thinking")
            body["enable_thinking"] = False
            # 追问返回数组，ReAct 同时允许工具 JSON 和 final 标签，均不能强制为对象。
            if role.startswith("planner_") or role in {
                "memory_retrieval",
                "memory_summary",
                "product_filter",
                "eval_judge",
                "eval_gen",
            }:
                body["response_format"] = {"type": "json_object"}
                body["messages"] = [
                    dict(
                        messages[0],
                        content=messages[0]["content"]
                        + "\n只返回合法 JSON 对象，字符串中的引号必须转义。",
                    ),
                    *messages[1:],
                ]
        if self.on_usage:
            body["stream_options"] = {"include_usage": True}
        async with httpx.AsyncClient(timeout=60, trust_env=False) as client:
            async with client.stream(
                "POST",
                self.url,
                headers={"Authorization": "Bearer " + self.key},
                json=body,
            ) as r:
                r.raise_for_status()
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    s = line[5:].strip()
                    if s == "[DONE]":
                        break
                    if not s:
                        continue
                    frame = json.loads(s)
                    if self.on_usage and frame.get("usage"):
                        self.on_usage(role, model, frame["usage"])
                    if frame.get("error"):
                        raise ValueError("Provider stream error")
                    for c in frame.get("choices") or []:
                        delta = c.get("delta", {}).get("content")
                        if delta:
                            yield delta

    async def need_summary(self, system, query):
        """需求摘要使用独立的小模型角色，输出为纯文本。"""
        messages = [
            dict(role="system", content=system),
            dict(role="user", content=query),
        ]
        async with llm_call(
            "thinking.need_summary", self.model_for("need_summary"), messages, 0.2
        ) as meta:
            text = "".join(
                [
                    x
                    async for x in self.chunks(
                        messages, "need_summary", temperature=0.2
                    )
                ]
            )
            meta.update(raw_output=text, raw_length=len(text))
            if text.strip().startswith("{"):
                obj = parse(text)
                text = obj.get("summary") or obj.get("text") or obj.get("content") or ""
            return text.strip()[:120]

    async def structured(self, system, query, role):
        messages = [
            dict(role="system", content=system),
            dict(role="user", content=query),
        ]
        async with llm_call(
            STAGES.get(role, role), self.model_for(role), messages
        ) as meta:
            if role == "memory_retrieval":
                # 元数据提取失败不应阻止模型调用。
                try:
                    meta["candidate_count"] = len(json.loads(query)["records"])
                except (ValueError, KeyError, TypeError):
                    pass
            raw = "".join([x async for x in self.chunks(messages, role)])
            meta.update(raw_output=raw, raw_length=len(raw))
            return parse(raw)
