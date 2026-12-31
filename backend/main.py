import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from backend.config import Settings, settings
from backend.database import application_engine, ready
from backend.monitoring import event, logger


def create_app(config: Settings | None = None):
    cfg = config or settings()
    dev = cfg.app_env == "development"

    @asynccontextmanager
    async def lifespan(app):
        logger.setLevel(cfg.log_level)
        engine = (
            application_engine(cfg) if cfg.database_url.get_secret_value() else None
        )
        app.state.engine = engine
        event(logging.INFO, "started")
        try:
            yield
        finally:
            if engine is not None:
                await run_in_threadpool(engine.dispose)
            event(logging.INFO, "stopped")

    app = FastAPI(
        title=cfg.app_name,
        lifespan=lifespan,
        openapi_url="/openapi.json" if dev else None,
    )

    if dev:
        from backend.api.voice import install

        install(app)
        if cfg.voice_data_mode == "snapshot":
            from backend.api.catalogue import install as install_catalogue

            install_catalogue(app)

    from backend.admin import install as install_admin

    install_admin(app)

    @app.middleware("http")
    async def safe_errors(request: Request, call_next):
        try:
            return await call_next(request)
        except SQLAlchemyError:
            event(logging.WARNING, "application_database_unavailable")
            return JSONResponse({"detail": "Application database unavailable"}, 503)
        except Exception:
            event(logging.ERROR, "request_failed")
            return JSONResponse({"detail": "Internal server error"}, 500)

    @app.get("/health")
    def health():
        return {
            "status": "healthy",
            "service": "ai-receptionist",
            "environment": cfg.app_env,
        }

    @app.get("/ready")
    def readiness():
        try:
            if app.state.engine is not None and ready(app.state.engine):
                return {"status": "ready"}
        except SQLAlchemyError:
            event(logging.WARNING, "database_unavailable")
        return JSONResponse({"status": "unavailable"}, 503)

    @app.get("/api/v1/status")
    def status():
        return {"service": "ai-receptionist", "phase": 4, "api_version": "v1"}

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    config = settings()
    uvicorn.run(app, host=config.app_host, port=config.app_port, access_log=False)
