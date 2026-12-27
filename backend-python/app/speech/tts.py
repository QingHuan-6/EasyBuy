"""Optional speech providers. Credentials originate only from the server environment."""

import asyncio
import base64
import hmac
import json
import os
from email.utils import formatdate
from urllib.parse import urlencode, urlsplit

import httpx
from websockets.asyncio.client import connect

from app.configcenter.configuration import value
from app.core.errors import fail
from app.core.values import js, uid


def b64(data):
    return base64.b64encode(data).decode()


class Speech:
    def __init__(self):
        self.provider = (
            "doubao"
            if os.getenv("TTS_PROVIDER", value("tts.provider")) == "doubao"
            else "xunfei"
        )
        self.doubao = self.provider == "doubao"
        self.app = self.get("app_id")
        self.key = self.get(
            "api_key", os.getenv("DOUBAO_TTS_TOKEN", "") if self.doubao else ""
        )
        self.secret = self.get("api_secret")
        self.voice = self.get("voice")
        self.encoding = (
            self.get("encoding", "mp3")
            if self.doubao
            else self.get("audio_encoding", "lame")
        )
        self.timeout = self.bound("timeout_seconds", 20, 1, 60)
        self.limit = self.bound("max_runes", 800, 1, 2000)
        self.enabled = bool(
            self.get("enabled") == "true"
            and self.app
            and self.key
            and (self.get("cluster") if self.doubao else self.secret)
        )

    def get(self, k, default=""):
        key = f"{self.provider}.tts.{k}"
        return os.getenv(key.replace(".", "_").upper()) or value(key) or default

    def bound(self, k, default, low, high):
        return min(high, max(low, type(default)(self.get(k, default))))

    def config(self):
        return dict(
            enabled=self.enabled,
            provider=self.provider,
            voice=self.voice,
            max_text_chars=self.limit,
        )

    async def synthesize(self, b):
        if not self.enabled:
            fail("tts_not_enabled", "当前后端未配置讯飞语音合成", 501)
        text = b.get("text", "").strip()
        if not text:
            fail("empty_text", "合成文本不能为空")
        if len(text) > self.limit:
            fail("text_too_long", "合成文本过长")
        voice = b.get("voice", "").strip() or self.voice
        fn = self.request_doubao if self.doubao else self.request_xunfei
        try:
            audio = await asyncio.wait_for(fn(text, voice), self.timeout)
            if not audio:
                raise ValueError()
        except Exception:
            fail("tts_failed", "语音合成服务暂时不可用", 502)
        mime = {
            "mp3": "audio/mpeg",
            "lame": "audio/mpeg",
            "wav": "audio/wav",
            "opus": "audio/ogg",
            "ogg": "audio/ogg",
        }.get(self.encoding, "application/octet-stream")
        return audio, mime

    async def request_doubao(self, text, voice):
        payload = dict(
            app=dict(appid=self.app, token=self.key, cluster=self.get("cluster")),
            user=dict(uid=self.get("uid", "xzxg-shop")),
            audio=dict(
                voice_type=voice,
                encoding=self.encoding,
                speed_ratio=self.bound("speed_ratio", 1.0, 0.5, 2.0),
                volume_ratio=self.bound("volume_ratio", 1.0, 0.1, 3.0),
                pitch_ratio=self.bound("pitch_ratio", 1.0, 0.5, 2.0),
            ),
            request=dict(
                reqid=uid("tts"),
                text=text,
                text_type=self.get("text_type", "plain"),
                operation=self.get("operation", "query"),
                with_frontend=self.bound("with_frontend", 1, 0, 1),
                frontend_type=self.get("frontend_type", "unitTson"),
            ),
        )
        async with httpx.AsyncClient(trust_env=False, timeout=self.timeout) as client:
            r = await client.post(
                "https://openspeech.bytedance.com/api/v1/tts",
                json=payload,
                headers={"Authorization": "Bearer;" + self.key},
            )
            obj = r.raise_for_status().json()
            if obj["code"] not in (0, 3000):
                raise ValueError()
            return base64.b64decode(obj["data"], validate=True)

    async def request_xunfei(self, text, voice):
        base = "wss://tts-api.xfyun.cn/v2/tts"
        host = urlsplit(base).hostname
        date = formatdate(usegmt=True)
        plain = f"host: {host}\ndate: {date}\nGET /v2/tts HTTP/1.1"
        signature = b64(hmac.digest(self.secret.encode(), plain.encode(), "sha256"))
        header = f'api_key="{self.key}", algorithm="hmac-sha256", headers="host date request-line", signature="{signature}"'
        url = (
            base
            + "?"
            + urlencode(dict(authorization=b64(header.encode()), date=date, host=host))
        )
        payload = dict(
            common=dict(app_id=self.app),
            business=dict(
                aue=self.encoding,
                sfl=1,
                vcn=voice,
                tte=self.get("text_encoding", "UTF8"),
                **{k: self.bound(k, 50, 0, 100) for k in ("speed", "volume", "pitch")},
            ),
            data=dict(status=2, text=b64(text.encode())),
        )
        out = bytearray()
        async with connect(url, proxy=None, origin="http://localhost/") as ws:
            await ws.send(js(payload))
            async for frame in ws:
                r = json.loads(frame)
                if r["code"] != 0:
                    raise ValueError()
                out.extend(base64.b64decode(r["data"]["audio"]))
                if r["data"]["status"] == 2:
                    break
        return bytes(out)
