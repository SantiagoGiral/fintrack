"""Aplicación principal FastAPI de FINTRACK Intelligence."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from fintrack.api.routes import accounts, analytics, assistant, auth, budgets, cashflow, dashboard, reports, transactions
from fintrack.config import Settings, get_settings
from fintrack.database import get_session_factory, init_db
from fintrack.seed import seed_demo_data

logger = logging.getLogger(__name__)


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    settings = custom_settings or get_settings()
    logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        init_db(settings)
        db = get_session_factory()()
        try:
            seed_demo_data(db)
        finally:
            db.close()
        logger.info("FINTRACK iniciado correctamente (env=%s)", settings.env)
        yield

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Plataforma web de inteligencia y gestión financiera con precisión contable Decimal, "
            "presupuestos con alertas, flujo de caja acumulado, obligaciones, proyecciones con "
            "incertidumbre explícita, reportes Excel/PDF y asistente financiero inteligente."
        ),
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("Error no controlado en %s %s: %s", request.method, request.url.path, exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Error interno del servidor al procesar la operación financiera."},
        )

    @app.get("/api/v1/health", tags=["Salud"])
    def health_check() -> dict[str, str]:
        return {"status": "ok", "service": settings.app_name, "version": settings.app_version}

    prefix = "/api/v1"
    app.include_router(auth.router, prefix=prefix)
    app.include_router(accounts.router, prefix=prefix)
    app.include_router(transactions.router, prefix=prefix)
    app.include_router(budgets.router, prefix=prefix)
    app.include_router(cashflow.router, prefix=prefix)
    app.include_router(analytics.router, prefix=prefix)
    app.include_router(dashboard.router, prefix=prefix)
    app.include_router(reports.router, prefix=prefix)
    app.include_router(assistant.router, prefix=prefix)

    frontend_dir = Path(__file__).resolve().parent.parent / "frontend"
    if frontend_dir.exists():
        app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")

    return app


app = create_app()
