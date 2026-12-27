import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import commerce as biz
from app.backoffice import prompts
from app.configcenter import configuration
from app.conversation import long_term
from app.httpapi import errors
from app.httpapi.middleware import BodyLimit
from app.httpapi.routers import (
    accounts,
    cart,
    catalog,
    conversation,
    evaluation,
    files,
    management,
    orders,
    speech,
)
from app.rag import indexing
from app.store import memories
from app.store.mysql import db


def close_expired():
    with db() as d:
        biz.expire(d)


async def timer():
    while True:
        try:
            await asyncio.to_thread(close_expired)
        except Exception:
            logging.exception("Order timeout check failed")
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app):
    configuration.restore()
    await asyncio.to_thread(prompts.seed_prompts)
    if long_term.configured():
        await asyncio.to_thread(memories.migrate)
    tasks = [
        asyncio.create_task(timer()),
        asyncio.create_task(indexing.worker()),
        asyncio.create_task(configuration.watch()),
    ]
    if long_term.configured():
        tasks.append(asyncio.create_task(long_term.worker()))
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(lifespan=lifespan)
app.add_middleware(BodyLimit)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

errors.install(app)


@app.get("/api/v1/health")
def health():
    return {"status": "ok"}


for router in [
    accounts.router,
    files.router,
    evaluation.router,
    speech.router,
    conversation.router,
    catalog.router,
    cart.router,
    orders.router,
    management.router,
]:
    app.include_router(router, prefix="/api/v1")
