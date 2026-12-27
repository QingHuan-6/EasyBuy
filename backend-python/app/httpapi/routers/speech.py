import asyncio
import json
import time

from fastapi import (
    APIRouter,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import Response

from app.accounts import service as account
from app.core.errors import ShopError, fail
from app.httpapi.dependencies import Context, bearer
from app.speech.asr import transcribe
from app.speech.tts import Speech

router = APIRouter(tags=["speech"])


@router.get("/speech/realtime")
def realtime(ctx: Context):
    fail("bad_request", "请使用 WebSocket")


@router.get("/speech/tts/config")
def config(ctx: Context):
    return Speech().config()


@router.post("/speech/tts")
async def synthesize(ctx: Context):
    if ctx.size > 32768:
        fail()
    audio, mime = await Speech().synthesize(ctx.body)
    return Response(audio, media_type=mime, headers={"Cache-Control": "no-store"})


@router.websocket("/speech/realtime")
async def voice(ws: WebSocket):
    try:
        await asyncio.to_thread(account.authenticate, bearer(ws), "user")
    except ShopError:
        return await ws.close(1008)
    if ws.query_params.get("sample_rate", "16000") != "16000":
        return await ws.close(1008)
    await ws.accept()
    await ws.send_json(dict(type="ready"))
    buf = bytearray()
    deadline = time.monotonic() + 100
    message = "未识别到语音"
    try:
        while True:
            e = await asyncio.wait_for(ws.receive(), deadline - time.monotonic())
            if e["type"] == "websocket.disconnect":
                return
            raw = e.get("bytes") or b""
            if e.get("text") or raw.startswith(b'{"type"'):
                control = json.loads(e.get("text") or raw)
                if control.get("type") == "cancel":
                    return
                if control.get("type") == "end":
                    break
                if int(control.get("sample_rate") or 16000) != 16000:
                    message = "请使用 16kHz PCM"
                    raise ValueError()
            else:
                buf.extend(raw)
            if len(buf) > 1920000:
                message = "录音最长 60 秒"
                raise ValueError()
        if len(buf) < 320 or len(buf) % 2:
            message = "录音过短或格式不正确"
            raise ValueError()
        text = await transcribe(bytes(buf))
        await ws.send_json(dict(type="final", text=text, seq=1))
    except WebSocketDisconnect:
        return
    except Exception:
        await ws.send_json(dict(type="error", code="local_asr_error", message=message))
    finally:
        if ws.client_state.name == "CONNECTED":
            await ws.close()
