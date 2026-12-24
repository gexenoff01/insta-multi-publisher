from contextlib import asynccontextmanager
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from .config import settings
from .db import Base, engine
from . import models  # noqa: F401

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(title=settings.app_name, version="0.1.1", lifespan=lifespan)
if settings.allowed_origins:
    app.add_middleware(CORSMiddleware, allow_origins=[x.strip() for x in settings.allowed_origins.split(",") if x.strip()], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

@app.get("/")
def root():
    return {"name": settings.app_name, "status": "running", "version": "0.1.1"}

@app.get("/health")
def health():
    return {"ok": True, "environment": settings.environment}

@app.get("/auth/callback", response_class=HTMLResponse)
def auth_callback(
    code: str | None = Query(default=None),
    error: str | None = Query(default=None),
    error_description: str | None = Query(default=None),
    state: str | None = Query(default=None),
):
    # Initial callback landing route only. Code exchange and state validation
    # are intentionally not enabled until the Unified Login flow is completed.
    if error:
        safe_error = "Authorization was cancelled or denied."
        return HTMLResponse(
            f"<html><body><h2>Instagram connection not completed</h2><p>{safe_error}</p></body></html>",
            status_code=400,
        )
    if not code:
        return HTMLResponse(
            "<html><body><h2>Instagram callback is online</h2><p>Waiting for an authorization response.</p></body></html>",
            status_code=200,
        )
    return HTMLResponse(
        "<html><body><h2>Authorization response received</h2><p>The secure token exchange is not enabled yet. You can close this page.</p></body></html>",
        status_code=200,
    )

@app.get("/config-check")
def config_check():
    return {"meta_app_id_configured": bool(settings.meta_app_id), "meta_app_secret_configured": bool(settings.meta_app_secret), "meta_redirect_uri_configured": bool(settings.meta_redirect_uri), "token_encryption_key_configured": bool(settings.token_encryption_key), "oauth_enabled": False, "publishing_enabled": False, "note": "Callback landing route exists; secure Unified Login state validation and token exchange are not enabled yet."}
