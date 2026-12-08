"""FastAPI + Jinja2 + HTMX 接入层：按 5 大模块组织路由。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from jobpilot.db.base import init_db
from jobpilot.web.routes_core import router as core_router
from jobpilot.web.routes_interview import router as interview_router
from jobpilot.web.routes_premium import router as premium_router
from jobpilot.web.routes_profile import router as profile_router
from jobpilot.web.routes_settings import router as settings_router
from jobpilot.web.routes_studio import router as studio_router
from jobpilot.web.routes_volume import router as volume_router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_db()
    yield


app = FastAPI(title="JobPilot", lifespan=lifespan)
app.include_router(profile_router)
app.include_router(premium_router)
app.include_router(volume_router)
app.include_router(studio_router)
app.include_router(settings_router)
app.include_router(interview_router)
app.include_router(core_router)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}
