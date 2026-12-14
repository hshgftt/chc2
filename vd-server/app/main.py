from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import meta, pages, platforms, projects, revisions, structure
from app.config import settings
from app.db import SessionLocal, engine
from app.models import Base
from app.services.versioning import RevisionLocked, RevisionNotFound


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.auto_create:
        Base.metadata.create_all(engine)
    if settings.seed_demo:
        from app.seed import seed_all

        with SessionLocal() as session:
            seed_all(session)
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="VD 性能开发管理系统 —— 开发策划 / 目标定义（结构驱动）",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in (meta.router, structure.router, projects.router, pages.router, platforms.router, revisions.router):
    app.include_router(router, prefix=settings.api_prefix)


@app.exception_handler(LookupError)
async def _not_found(_request: Request, exc: LookupError):
    return JSONResponse(status_code=404, content={"detail": str(exc) or "资源不存在"})


@app.exception_handler(RevisionNotFound)
async def _rev_not_found(_request: Request, exc: RevisionNotFound):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(RevisionLocked)
async def _rev_locked(_request: Request, exc: RevisionLocked):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.get("/health")
def health():
    return {"status": "ok", "db": settings.db_url.split("://")[0], "version": "1.0.0"}