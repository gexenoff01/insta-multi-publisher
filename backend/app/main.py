import secrets
import hmac
from contextlib import asynccontextmanager
from urllib.parse import urlencode

from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse

from .config import settings
from .db import Base, engine
from . import models  # noqa: F401

STATE_COOKIE = "insta_oauth_state"

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(title=settings.app_name, version="0.2.0", lifespan=lifespan)
if settings.allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[x.strip() for x in settings.allowed_origins.split(",") if x.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

@app.get("/")
def root():
    return {"name": settings.app_name, "status": "running", "version": "0.2.0"}

@app.get("/health")
def health():
    return {"ok": True, "environment": settings.environment}

@app.get("/auth/login")
def auth_login():
    missing = [
        name for name, value in (
            ("META_APP_ID", settings.meta_app_id),
            ("META_CONFIG_ID", settings.meta_config_id),
            ("META_REDIRECT_URI", settings.meta_redirect_uri),
        ) if not value
    ]
    if missing:
        return HTMLResponse(
            "<h2>Meta login is not configured</h2><p>Set the required server environment variables.</p>",
            status_code=503,
        )

    state = secrets.token_urlsafe(32)
    params = {
        "client_id": settings.meta_app_id,
        "config_id": settings.meta_config_id,
        "display": "popup",
        "override_default_response_type": "true",
        "redirect_uri": settings.meta_redirect_uri,
        "response_type": "code",
        "state": state,
        "prompt": "login",
    }
    response = RedirectResponse(
        "https://www.facebook.com/dialog/oauth?" + urlencode(params),
        status_code=302,
    )
    response.set_cookie(
        key=STATE_COOKIE,
        value=state,
        max_age=600,
        httponly=True,
        secure=settings.meta_redirect_uri.startswith("https://"),
        samesite="lax",
        path="/auth/callback",
    )
    return response

@app.get("/auth/callback", response_class=HTMLResponse)
def auth_callback(
    request: Request,
    code: str | None = Query(default=None),
    error: str | None = Query(default=None),
    error_description: str | None = Query(default=None),
    state: str | None = Query(default=None),
):
    cookie_state = request.cookies.get(STATE_COOKIE)
    valid_state = bool(state and cookie_state and hmac.compare_digest(state, cookie_state))
    response_headers = {"Cache-Control": "no-store"}

    if error:
        response = HTMLResponse(
            "<html><body><h2>Instagram connection not completed</h2><p>Authorization was cancelled or denied.</p></body></html>",
            status_code=400,
            headers=response_headers,
        )
    elif not valid_state:
        response = HTMLResponse(
            "<html><body><h2>Connection rejected</h2><p>Security check failed or the login session expired. Start again from the app.</p></body></html>",
            status_code=400,
            headers=response_headers,
        )
    elif not code:
        response = HTMLResponse(
            "<html><body><h2>Authorization code missing</h2><p>Start the connection again from the app.</p></body></html>",
            status_code=400,
            headers=response_headers,
        )
    else:
        response = HTMLResponse(
            "<html><body><h2>Meta authorization received</h2><p>The secure code exchange and account connection are the next backend step. No account has been connected yet.</p></body></html>",
            status_code=200,
            headers=response_headers,
        )

    response.delete_cookie(STATE_COOKIE, path="/auth/callback")
    return response

@app.get("/config-check")
def config_check():
    return {
        "meta_app_id_configured": bool(settings.meta_app_id),
        "meta_config_id_configured": bool(settings.meta_config_id),
        "meta_app_secret_configured": bool(settings.meta_app_secret),
        "meta_redirect_uri_configured": bool(settings.meta_redirect_uri),
        "token_encryption_key_configured": bool(settings.token_encryption_key),
        "login_url_enabled": bool(settings.meta_app_id and settings.meta_config_id and settings.meta_redirect_uri),
        "oauth_code_exchange_enabled": False,
        "publishing_enabled": False,
        "note": "Login redirect and one-time browser state validation are implemented; code exchange, token storage, and publishing are not enabled yet.",
    }
}
