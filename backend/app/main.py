import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import ai, assessments, auth, health, hr, student
from app.core.config import settings
from app.core.errors import register_exception_handlers
from app.core.security import init_firebase_admin

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    init_firebase_admin()
    logger.info("Allowed CORS origins: %s", settings.cors_origins_list)
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        description="Don't just claim your skills. Prove them.",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Accept",
            "X-Firebase-AppCheck",
        ],
    )

    register_exception_handlers(app)

    prefix = settings.API_V1_PREFIX
    app.include_router(health.router, prefix=prefix)
    app.include_router(auth.router, prefix=prefix)
    app.include_router(student.router, prefix=prefix)
    app.include_router(hr.router, prefix=prefix)
    app.include_router(assessments.router, prefix=prefix)
    app.include_router(ai.router, prefix=prefix)

    @app.get("/", tags=["Root"])
    async def root() -> dict:
        return {
            "name": settings.APP_NAME,
            "tagline": "Don't just claim your skills. Prove them.",
            "docs": "/docs",
            "health": f"{prefix}/health",
        }

    return app


app = create_app()
