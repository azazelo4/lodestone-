import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert

from . import delivery, importers, portfolio, providers
from .config import get_settings
from .db import engine, session_factory
from .models import User, utcnow
from .routers import (
    admin,
    attachments,
    auth,
    docs,
    finance,
    imports,
    issues,
    notifications,
    planning,
    projects,
    setup,
    users,
)
from .routers import (
    portfolio as portfolio_api,
)
from .security import hash_password

log = logging.getLogger("lodestone")


def bootstrap():
    """Builtin roles, sign-in providers / setup wizard state, then the break-glass admin."""
    with session_factory()() as db:
        providers.bootstrap(db)
        portfolio.bootstrap(db)
    bootstrap_admin()


def bootstrap_admin():
    """Creates/updates the break-glass local admin from env (LODESTONE_ADMIN_USERNAME/PASSWORD)."""
    s = get_settings()
    if not (s.admin_username and s.admin_password):
        return
    name = s.admin_username.lower()
    with session_factory()() as db:
        # several workers/replicas start at once: insert-if-missing must not race
        created = db.execute(pg_insert(User).values(
            id=uuid.uuid4(), username=name, display_name="Administrator", source="local", is_admin=True,
            is_active=True, created_at=utcnow()).on_conflict_do_nothing(index_elements=["username"])).rowcount
        if created:
            log.info("bootstrap admin created: %s", name)
        u = db.scalar(select(User).where(User.username == name))
        u.password_hash, u.is_admin, u.is_active, u.source = hash_password(s.admin_password), True, True, "local"
        db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    if s.secret_key == "change-me":
        log.warning("LODESTONE_SECRET_KEY is the default value — set a random secret in production")
    bootstrap()
    importers.fail_interrupted()
    worker = None
    if s.notify_worker:
        worker = delivery.Worker()
        worker.start()
    yield
    if worker:
        worker.stop.set()


app = FastAPI(title="Lodestone", version="0.1.0", lifespan=lifespan, docs_url="/api/docs",
              openapi_url="/api/openapi.json", redoc_url=None)

for r in (auth.router, setup.router, admin.router, users.router, projects.router, issues.router,
          notifications.router, planning.router, docs.router, imports.router, finance.router, attachments.router,
          portfolio_api.router):
    app.include_router(r)


UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
# the web UI: own scripts only; inline styles for React style={...}; images also from https (imported pages)
APP_CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
           "img-src 'self' data: blob: https:; font-src 'self' data:; connect-src 'self'; object-src 'none'; "
           "base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
API_CSP = "default-src 'none'; frame-ancestors 'none'"


def _same_origin(request: Request) -> bool:
    """Browsers say where a request comes from. Writes from another site, sibling subdomains of a corporate domain
    included (SameSite=Lax cookies reach those), are refused. Clients without these headers (curl, scripts) pass."""
    site = request.headers.get("sec-fetch-site")
    if site in ("cross-site", "same-site"):
        return False
    origin = request.headers.get("origin")
    if origin is None:
        return True
    own = {urlsplit(get_settings().base_url)._replace(path="", query="", fragment="").geturl().rstrip("/")}
    host = request.headers.get("host")
    if host:
        own |= {f"http://{host}", f"https://{host}"}
    return origin.rstrip("/") in own


@app.middleware("http")
async def security_headers(request: Request, call_next):
    path = request.url.path
    if request.method in UNSAFE and path.startswith("/api/") and not _same_origin(request):
        return JSONResponse({"detail": "Cross-site request refused"}, status_code=403)
    resp = await call_next(request)
    h = resp.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("Referrer-Policy", "same-origin")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
    h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if get_settings().cookie_secure:
        h.setdefault("Strict-Transport-Security", "max-age=31536000")
    if path.startswith("/api/docs") or path == "/api/openapi.json":
        pass  # Swagger UI loads its own scripts
    elif path.startswith("/api/"):
        h.setdefault("Cache-Control", "no-store")
        h.setdefault("Content-Security-Policy", API_CSP)
    else:
        h.setdefault("Content-Security-Policy", APP_CSP)
    return resp


@app.get("/healthz", include_in_schema=False)
def healthz():
    with engine().connect() as c:
        c.execute(text("select 1"))
    return {"status": "ok"}


@app.exception_handler(404)
async def not_found(request: Request, exc):
    """API 404s stay JSON; everything else falls back to the SPA so client-side routes work on reload."""
    static = get_settings().static_dir
    if not request.url.path.startswith("/api/") and static and (Path(static) / "index.html").exists():
        return FileResponse(Path(static) / "index.html")
    detail = getattr(exc, "detail", "Not found")
    return JSONResponse({"detail": detail}, status_code=404)


_static = get_settings().static_dir
if _static and Path(_static).is_dir():
    app.mount("/", StaticFiles(directory=_static, html=True), name="spa")
