import httpx

from app.core.settings import TOKEN


async def transcribe(pcm: bytes) -> str:
    async with httpx.AsyncClient(timeout=30, trust_env=False) as c:
        r = await c.post(
            "http://127.0.0.1:18004/asr",
            content=pcm,
            headers={"Authorization": "Bearer " + TOKEN},
        )
        text = r.raise_for_status().json()["text"]
        if not text:
            raise ValueError()
    return text
