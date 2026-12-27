"""Enforce the JSON byte limit before FastAPI binds typed request bodies."""

from fastapi.responses import JSONResponse

from app.core.values import uid

MAX_JSON = 2**21


class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in (
            "/api/v1/files",
            "/api/v1/uploads/avatar",
        ):
            return await self.app(scope, receive, send)
        size = 0

        async def limited():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_JSON:
                from fastapi import HTTPException

                raise HTTPException(
                    413,
                    detail={
                        "code": "body_limit",
                        "message": "请求过大",
                        "request_id": uid("req"),
                    },
                )
            return message

        length = dict(scope["headers"]).get(b"content-length", b"0")
        if length.isdigit() and int(length) > MAX_JSON:
            response = JSONResponse(
                {"code": "body_limit", "message": "请求过大", "request_id": uid("req")},
                413,
            )
            return await response(scope, receive, send)
        await self.app(scope, limited, send)
