import httpx
import pymysql
from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.errors import ShopError
from app.core.values import uid


async def error(request, exc):
    data = {"code": "bad_request", "message": "参数不合法"}
    code = 400
    if isinstance(exc, HTTPException):
        code = exc.status_code
        if isinstance(exc.detail, dict):
            data = exc.detail
    elif isinstance(exc, ShopError):
        code = exc.status_code
        data = exc.detail
    elif isinstance(exc, pymysql.IntegrityError):
        code = 409
        data = dict(code="conflict", message="记录冲突")
    elif isinstance(exc, httpx.HTTPError):
        code = 502
        data = dict(code="upstream_error", message="上游服务调用失败")
    return JSONResponse({**data, "request_id": uid("req")}, status_code=code)


def install(app):
    for exc in (
        ShopError,
        RequestValidationError,
        HTTPException,
        pymysql.IntegrityError,
        pymysql.DataError,
        ValueError,
        KeyError,
        TypeError,
        httpx.HTTPError,
    ):
        app.add_exception_handler(exc, error)
