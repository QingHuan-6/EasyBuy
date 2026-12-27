from fastapi import APIRouter

from app.accounts import service as account
from app.httpapi.dependencies import Context
from app.httpapi.schemas import Credentials, SignedIn

router = APIRouter(tags=["accounts"])


@router.post("/auth/login", response_model=SignedIn, response_model_exclude_none=True)
@router.post(
    "/auth/register",
    response_model=SignedIn,
    response_model_exclude_none=True,
    status_code=201,
)
def sign(ctx: Context, body: Credentials):
    register = ctx.path.endswith("register")
    return account.sign(body.data(), register)


@router.post("/auth/logout")
@router.get("/auth/me")
@router.get("/account/profile")
@router.patch("/account/profile")
@router.patch("/account/contact")
@router.delete("/account")
def profile(ctx: Context):
    if ctx.body.get("nickname") and not ctx.body.get("display_name"):
        ctx.body["display_name"] = ctx.body["nickname"]
    return account.manage(ctx.account, ctx.path, ctx.method, ctx.body, ctx.token)
