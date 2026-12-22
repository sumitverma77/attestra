"""The web application. Sign-in uses an HttpOnly cookie, and every route that writes names the role it needs."""
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError

from ..ai import claude
from ..core.numbers import NumberError
from ..documents import pages
from ..store import ledger
from . import accounts, appraisals, documents, facts, notes, passages, policy, review, templates

AREAS = (accounts, policy, templates, appraisals, documents, facts, passages, notes, review)


def create_app(database_url: str | None = None) -> FastAPI:
    app = FastAPI(title="Attestra", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.engine = ledger.make_engine(database_url)

    @app.middleware("http")
    async def same_origin(request: Request, call_next):
        """Other sites, and other apps on this machine, may not act through the user's cookie."""
        site = request.headers.get("sec-fetch-site", "none")
        if request.method not in {"GET", "HEAD"} and site not in {"same-origin", "none"}:
            return JSONResponse({"detail": "This request came from another site."}, 403)
        return await call_next(request)

    @app.exception_handler(ledger.LedgerError)
    @app.exception_handler(NumberError)
    @app.exception_handler(pages.PageError)
    def rule_broken(_: Request, e: ValueError):
        status = 409 if isinstance(e, ledger.StaleVersion) else 503 if isinstance(e, claude.AiError) else 422
        return JSONResponse({"detail": str(e)}, status)

    @app.exception_handler(IntegrityError)
    def raced(_: Request, e: IntegrityError):
        return JSONResponse({"detail": "Someone else changed this at the same time. Reload and try again."}, 409)

    for area in AREAS:
        app.include_router(area.router, prefix="/api")
    ui = Path(__file__).resolve().parents[3] / "frontend" / "dist"
    if ui.is_dir():
        app.mount("/", StaticFiles(directory=ui, html=True))
    return app
