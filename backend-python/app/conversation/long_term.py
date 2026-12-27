"""跨会话偏好。显式开通后仅处理新消息，后台抽取与数据库锁分离。"""

import asyncio
import logging
import os
import re

from app.agent.memory.state import REVOKE, UNSAFE, extract, readback_kind
from app.core.settings import cfg
from app.store import memories

# 同义字段统一到受控属性，避免纠正、删除时漏掉旧别名。
FIELDS = {
    "鞋码": ("鞋靴", "鞋码|鞋子尺码|鞋号|鞋子尺寸|鞋靴尺码"),
    "脚长": ("鞋靴", "脚长|足长"),
    "服装尺码": ("服饰", "衣服尺码|上衣尺码|服装尺码|衣码|尺码"),
    "颜色偏好": ("通用", "颜色偏好|偏好颜色|喜欢的颜色|颜色|色彩偏好"),
    "惯用手": ("通用", "惯用手|用手习惯|惯用手偏好"),
    "手机品牌": ("数码", "手机品牌|手机型号|手机"),
    "相机品牌": ("数码", "相机品牌|相机型号|相机"),
    "饮品偏好": ("食品", "饮品偏好|饮料偏好|咖啡偏好|饮品|饮料|咖啡"),
    "运动习惯": ("运动", "运动习惯|运动偏好|运动项目|运动"),
    "香味偏好": ("通用", "香味偏好|香型偏好|香味"),
}


def configured():
    return os.getenv("SHOP_MEMORY_PERSIST") == "1"


def allowed(aid):
    return bool(
        configured()
        and aid
        and os.getenv("SHOP_MEMORY_CROSS_SESSION") == "1"
        and cfg["memory.enabled"]["config_value"] == "true"
        and aid in os.getenv("SHOP_MEMORY_ACCOUNTS", "").split(",")
    )


def forget_keys(text):
    if not re.match(
        r"^(?:请|帮我|麻烦|请帮我|你)?(?:忘掉|忘记|清除|清空|删除|别再记|不要再记)",
        text.strip(),
    ) or re.search("购物车|订单|商品|[?？]|吗|不要删|别删|忘记.*了", text):
        return set()
    if re.fullmatch(
        r"(?:请|帮我|麻烦|请帮我|你)?(?:忘掉|忘记|清除|清空|删除)(?:我的)?(?:全部|所有)?(?:长期)?(?:记忆|偏好)[。！!]*",
        text.strip(),
    ):
        return {"*"}
    keys = {k for k, (_, pattern) in FIELDS.items() if re.search(pattern, text)}
    if "鞋码" in keys and not re.search("衣服|服装|上衣", text):
        keys.discard("服装尺码")
    return keys


def candidate(text):
    return bool(
        text
        and len(text) <= 160
        and re.search("我|习惯|喜欢|平时|偏好|常用|尺码|鞋码|更正|改成|记住", text)
        and not (
            UNSAFE.search(text)
            or REVOKE.search(text)
            or readback_kind(text)
            or re.search(
                r"假如|如果|[?？]|这次|临时|送给|给我?爸|给我?妈|朋友|同事|室友|孩子|姐姐|妹妹|帮.{1,4}买|不想记|不记录|不要存",
                text,
            )
        )
    )


def enqueue(d, aid, sid, rid, text):
    if allowed(aid) and (forget_keys(text) or candidate(text)):
        memories.enqueue(d, aid, sid, rid)


async def process_one(model, aid):
    if not allowed(aid) or not model.enabled:
        return False
    job = await asyncio.to_thread(memories.claim, aid)
    if not job:
        return False
    try:
        facts = {}
        text = job["content"]
        if candidate(text) and not forget_keys(text):
            state = await extract(
                model, [dict(record_id=job["run_id"], user_query=text)], True
            )
            for attribute, item in state.items():
                for key, (category, pattern) in FIELDS.items():
                    if re.fullmatch(pattern, attribute):
                        facts[key] = (category, item["value"])
                        break
        if allowed(aid):
            await asyncio.to_thread(memories.commit, job, facts)
    except Exception as exc:
        await asyncio.to_thread(memories.retry, job)
        logging.warning("memory job failed: %s", type(exc).__name__)
    return True


async def worker():
    from app.llm import Model

    model = Model()
    while True:
        busy = False
        try:
            for aid in os.getenv("SHOP_MEMORY_ACCOUNTS", "").split(","):
                if await process_one(model, aid):
                    busy = True
        except Exception as exc:
            logging.warning("memory worker unavailable: %s", type(exc).__name__)
        await asyncio.sleep(0.1 if busy else 2)


async def read(model, aid):
    if not allowed(aid):
        return {}, "empty"
    # 后台尚未抢占时，允许回问帮助完成最近的增量。
    await process_one(model, aid)
    if await asyncio.to_thread(memories.pending, aid):
        return {}, "unavailable"
    facts = await asyncio.to_thread(memories.load, aid)
    return facts, "mysql" if facts else "empty"
