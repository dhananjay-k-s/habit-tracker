"""App factory. Run with:  uvicorn lifemanager.main:app  (see scripts\\run-server.ps1)."""

import asyncio
import hashlib
import logging
import mimetypes
from contextlib import asynccontextmanager
import re
from datetime import datetime
from pathlib import Path
from typing import Callable

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api import public, router
from .backup import CopyFolderMissing, backup_now, copy_backups
from .config import Settings, load_dotenv
from .db import migrate

STATIC = Path(__file__).parent / "static"
# Windows doesn't always know WebP; without this the photos go out as
# application/octet-stream, which browsers may refuse with nosniff.
mimetypes.add_type("image/webp", ".webp")
log = logging.getLogger("lifemanager")

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}


ASSET_RE = re.compile(r'(/static/[\w./-]+\.(?:js|css|png|svg|webp))"')


def fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def render_index() -> str:
    """index.html with each /static/ asset URL given ?v=<content hash>, so browsers
    never combine a new page with a cached old script or stylesheet."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")

    def add_version(m: re.Match) -> str:
        url = m.group(1)
        file = STATIC / url.removeprefix("/static/")
        return f'{url}?v={fingerprint(file)}"' if file.exists() else m.group(0)

    return ASSET_RE.sub(add_version, html)


def daily_backup(settings: Settings, clock: Callable[[], datetime]):
    """Make today's backup if there isn't one yet. Never raises: a failed backup
    must not stop the server."""
    try:
        made = backup_now(settings.db_path, settings.backup_dir, settings.backup_keep,
                          today=clock().date())
        if made:
            log.info("Backup written: %s", made)
    except Exception as e:  # noqa: BLE001
        log.warning("Backup failed: %s", e)
        return None
    if settings.backup_copy_dir:
        try:
            for p in copy_backups(settings.backup_dir, settings.backup_copy_dir, settings.backup_keep):
                log.info("Backup copied to %s", p)
        except CopyFolderMissing as e:
            log.warning("%s. The copy will be tried again later.", e)
        except Exception as e:  # noqa: BLE001
            log.warning("Backup copy failed: %s", e)
    return made


async def backup_loop(settings: Settings, clock: Callable[[], datetime]) -> None:
    """While the server runs, check regularly; backup_now skips days already backed up."""
    while True:
        await asyncio.sleep(settings.backup_check_seconds)
        await asyncio.to_thread(daily_backup, settings, clock)


def create_app(settings: Settings, clock: Callable[[], datetime] = datetime.now) -> FastAPI:
    migrate(settings.db_path, settings.seed_demo_habits)
    daily_backup(settings, clock)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(backup_loop(settings, clock))
        try:
            yield
        finally:
            task.cancel()

    app = FastAPI(title="Life Manager", version=__version__, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.clock = clock

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        path = request.url.path
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif path.startswith("/static/"):
            # Always revalidate (cheap 304s); the ?v= URLs change when a file changes.
            response.headers["Cache-Control"] = "no-cache"
        return response

    app.include_router(public)
    app.include_router(router)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> HTMLResponse:
        return HTMLResponse(render_index(), headers={"Cache-Control": "no-cache"})

    @app.get("/manifest.webmanifest", include_in_schema=False)
    def manifest() -> FileResponse:
        return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")

    return app


def _app_from_env() -> FastAPI:
    load_dotenv(Path(".env"))
    settings = Settings.from_env()
    if not settings.token:
        log.warning("LM_TOKEN is not set: every data request will get 503.")
    return create_app(settings)


def __getattr__(name: str):
    """`app` is created on first access (uvicorn imports `lifemanager.main:app`),
    so importing this module in tests has no side effects."""
    if name == "app":
        globals()["app"] = _app_from_env()
        return globals()["app"]
    raise AttributeError(name)
