import asyncio
import time

from fastapi import (
    APIRouter,
    Request,
)
from fastapi.responses import FileResponse, JSONResponse, Response

from app.configcenter import configuration
from app.core.errors import fail, require
from app.core.settings import DATA, ROOT
from app.core.values import uid
from app.httpapi.dependencies import Context
from app.objectstore.objects import file_bytes, save_file

router = APIRouter(tags=["files"])


@router.get("/files/{rest:path}")
def download(ctx: Context):
    raw, mime = file_bytes(ctx.account, ctx.path.split("/")[-1])
    return Response(
        raw,
        media_type=mime,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline"
            if mime in ("image/png", "image/jpeg", "image/webp")
            else "attachment",
        },
    )


@router.post("/uploads/avatar")
@router.post("/files")
async def upload_file(request: Request, ctx: Context):
    return await upload(request, ctx.account, ctx.path)


avatar = ROOT / "backend-python/uploads/avatar"


def static(root, path):
    f = (root / path).resolve()
    if not f.is_relative_to(root.resolve()) or not f.is_file():
        fail("not_found", "文件不存在", 404)
    if f.suffix.lower() not in (".jpeg", ".jpg", ".webp", ".png", ".gif"):
        fail("forbidden", "仅允许访问图片", 403)
    return FileResponse(f, headers={"X-Content-Type-Options": "nosniff"})


async def upload(req, a, path):
    async with req.form(max_files=1, max_fields=8) as form:
        f = require(form.get("file"), "empty_file", "请选择文件", 400)
        limit = int(configuration.value("files.max_upload_bytes"))
        raw = await f.read(limit + 1)
        if not raw or len(raw) > limit:
            fail("upload_limit", "文件过大或为空", 413)
        mime = f.content_type or "application/octet-stream"
        if path == "uploads/avatar":
            ext = next(
                (
                    ext
                    for magic, ext in [
                        (b"\xff\xd8\xff", "jpg"),
                        (b"\x89PNG\r\n\x1a\n", "png"),
                    ]
                    if raw.startswith(magic)
                ),
                None,
            )
            if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
                ext = "webp"
            if not ext or len(raw) > 2097152:
                fail()
            avatar.mkdir(parents=True, exist_ok=True)
            name = uid("avatar") + "." + ext
            (avatar / name).write_bytes(raw)
            return dict(
                url="/api/v1/uploads/avatar/" + name, mime_type=mime, size=len(raw)
            )
        start = time.monotonic()
        meta = await asyncio.to_thread(
            save_file, a["account_id"], f.filename, mime, raw
        )
        return JSONResponse(
            dict(file=meta, upload_duration_ms=int(1000 * (time.monotonic() - start))),
            201,
        )


@router.get("/assets/ecommerce_agent_dataset/{rest:path}")
def assets(rest: str):
    return static(DATA, rest)


@router.get("/uploads/avatar/{rest:path}")
def avatars(rest: str):
    return static(avatar, rest)
