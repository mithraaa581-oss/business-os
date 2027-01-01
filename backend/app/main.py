import logging
import time
from contextlib import asynccontextmanager, nullcontext

from fastapi import FastAPI, Request
from sqlalchemy import text

from app import scheduler, website
from app.api import (
    activity, agents, analytics, approvals, assistant, authentication, autopilot, dashboard,
    collaborations, files, guide, passkeys, pins, schedule, simulator, workflows,
)
from app.api.deps import Db
from app.core.config import get_settings
from app.core.errors import error_response, install_error_handlers

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("business_os")

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Vercel keeps nothing running between visits. An outside clock calls api/schedule.py instead.
    with nullcontext() if settings.vercel else scheduler.running():
        yield


app = FastAPI(
    lifespan=lifespan,
    title="BUSINESS OS API",
    version="0.8.0",
    docs_url=None if settings.is_production else "/api/docs",
    redoc_url=None,
    openapi_url=None if settings.is_production else "/api/openapi.json",
)
install_error_handlers(app)


@app.middleware("http")
async def guard_and_log(request: Request, call_next):
    """Refuse state changes sent from other sites, and log every request."""
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin:
        # Vercel gives one site several addresses. The one being visited is its own, and a page elsewhere
        # can't change what the browser says here.
        own = settings.vercel and origin == f"https://{request.headers.get('host')}"
        if not own and origin.rstrip("/") not in settings.origins:
            return error_response(403, "origin_not_allowed", "This origin isn't allowed.")
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    elapsed = (time.perf_counter() - started) * 1000
    log.info(
        "%s %s %s %.0fms", request.method, request.url.path, response.status_code, elapsed
    )
    return response


@app.get("/api/health", tags=["System"])
def health(db: Db) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}


for module in (
    authentication, dashboard, analytics, agents, approvals, assistant, workflows, autopilot, guide,
    activity, collaborations, simulator, files, passkeys, pins, schedule,
):
    app.include_router(module.router)

if settings.frontend_dir:
    website.install(app, settings.frontend_dir)
