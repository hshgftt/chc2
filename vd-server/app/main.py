from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import access, meta, pages, platforms, projects, revisions, structure
from app.config import settings
from app.db import SessionLocal, engine
from app.errors import AppError
from app.models import Base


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

for router in (meta.router, structure.router, projects.router, pages.router, platforms.router, revisions.router, access.router):
    app.include_router(router, prefix=settings.api_prefix)


@app.exception_handler(LookupError)
async def _not_found(_request: Request, exc: LookupError):
    return JSONResponse(status_code=404, content={"detail": str(exc) or "资源不存在"})


@app.exception_handler(AppError)
async def _app_error(_request: Request, exc: AppError):
    return JSONResponse(status_code=exc.status_code, content=exc.to_payload())


@app.get("/health")
def health():
    return {"status": "ok", "db": settings.db_url.split("://")[0], "version": "1.0.0"}