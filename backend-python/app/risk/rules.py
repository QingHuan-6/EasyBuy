import json
import re

from app.core.settings import cfg


def check(content: str):
    rules = json.loads(cfg.get("risk.rules_json", {}).get("config_value", "[]"))
    if not rules:
        rules = [
            dict(
                words=["违法", "违禁", "假货", "绕过风控"],
                code="unsafe_request",
                message="这个请求涉及平台风控限制，无法继续处理。",
            )
        ]
    blocked = next(
        (
            x
            for x in rules
            if any(w and w.lower() in content.lower() for w in x.get("words", []))
            or (x.get("pattern") and re.search(x["pattern"], content))
        ),
        None,
    )
    if blocked and cfg["risk.enabled"]["config_value"] == "true":
        matched = next(
            (w for w in blocked.get("words", []) if w and w.lower() in content.lower()),
            blocked.get("pattern", ""),
        )
        return dict(blocked, matched=matched)


def check_account(account):
    """按配置检查账号状态，登录鉴权仍由 HTTP 层负责。"""
    statuses = cfg.get("risk.account_statuses", {}).get("config_value", "risk")
    status = (account.get("status") or "").strip().lower()
    blocked = {
        v.strip().lower() for v in ((statuses or "").strip() or "risk").split(",")
    }
    if cfg["risk.enabled"]["config_value"] == "true" and status and status in blocked:
        return dict(
            code="risk_account",
            message=cfg.get("risk.account_message", {}).get("config_value")
            or "当前账号命中平台风控限制，暂时无法继续使用导购 Agent。",
        )
