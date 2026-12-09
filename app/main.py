"""Application entry point: `python -m app.main`."""
from __future__ import annotations

import contextlib
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api import routes, ws
from .core.config import Settings, load_settings
from .core.logging import setup_logging
from .services.gateway import Gateway

WEB_DIR = Path(__file__).parent / "web" / "static"
log = logging.getLogger("app")


class NoCacheStatic(StaticFiles):
    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


def create_app(settings: Settings | None = None, *, gateway: Gateway | None = None) -> FastAPI:
    settings = settings or load_settings()
    setup_logging(settings.logging.level)
    gw = gateway or Gateway(settings)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        await gw.start()
        if gw.token:
            log.info("API token file: %s (never logged)", settings.path(settings.auth.token_file))
        log.info("writes are %s", "ENABLED" if settings.writes.enabled else "disabled")
        try:
            yield
        finally:
            await gw.stop()

    app = FastAPI(
        title="Viessmann Local Heating Assistant",
        version=__version__,
        description="Local gateway for Viessmann Optolink heating controllers. No cloud, no MQTT.",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.state.gateway = gw
    app.include_router(routes.public)
    app.include_router(routes.router)
    app.include_router(ws.router)
    if WEB_DIR.exists():
        app.mount("/", NoCacheStatic(directory=WEB_DIR, html=True), name="web")
    return app


def run() -> None:
    import uvicorn

    settings = load_settings()
    uvicorn.run(
        create_app(settings),
        host=settings.server.host,
        port=settings.server.port,
        access_log=False,
        server_header=False,
        log_level=settings.logging.level.lower(),
    )


if __name__ == "__main__":
    run()
