import secrets
import hmac
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select

from .config import settings
from .db import Base, engine, SessionLocal
from .models import InstagramAccount
from . import models  # noqa: F401

STATE_COOKIE = "insta_oauth_state"
GRAPH_API_VERSION = "v25.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_API_VERSION}"

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(title=settings.app_name, version="0.3.0", lifespan=lifespan)
if settings.allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[x.strip() for x in settings.allowed_origins.split(",") if x.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

def token_cipher() -> Fernet:
    if not settings.token_encryption_key:
        raise RuntimeError("TOKEN_ENCRYPTION_KEY is not configured")
    try:
        return Fernet(settings.token_encryption_key.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        raise RuntimeError("TOKEN_ENCRYPTION_KEY must be a valid Fernet key") from exc

def encrypt_token(token: str) -> str:
    return token_cipher().encrypt(token.encode("utf-8")).decode("utf-8")

def graph_get(path: str, params: dict):
    response = httpx.get(f"{GRAPH_BASE}/{path.lstrip('/')}", params=params, timeout=30.0)
    response.raise_for_status()
    data = response.json()
    if "error" in data:
        raise RuntimeError(data["error"].get("message", "Meta Graph API error"))
    return data

@app.get("/")
def root():
    return {"name": settings.app_name, "status": "running", "version": "0.3.0"}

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
            "<html><body><h2>Instagram connection not completed</h2><p>Authorization was cancelled or denied in Meta.</p></body></html>",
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
            "<html><body><h2>Authorization code missing</h2><p>Start the connection again.</p></body></html>",
            status_code=400,
            headers=response_headers,
        )
    elif not settings.meta_app_secret or not settings.token_encryption_key:
        response = HTMLResponse(
            "<html><body><h2>Server setup incomplete</h2><p>Meta secret or token encryption key is not configured.</p></body></html>",
            status_code=503,
            headers=response_headers,
        )
    else:
        try:
            # Facebook Login for Business returns an authorization code that is
            # exchanged server-side. The app secret never leaves this backend.
            token_data = graph_get("oauth/access_token", {
                "client_id": settings.meta_app_id,
                "client_secret": settings.meta_app_secret,
                "redirect_uri": settings.meta_redirect_uri,
                "code": code,
            })
            user_token = token_data["access_token"]
            pages_data = graph_get("me/accounts", {
                "fields": "id,name,access_token,tasks,instagram_business_account{id,username}",
                "access_token": user_token,
            })

            saved_count = 0
            db = SessionLocal()
            try:
                for page in pages_data.get("data", []):
                    ig = page.get("instagram_business_account")
                    page_token = page.get("access_token")
                    if not ig or not page_token or not ig.get("id"):
                        continue
                    account = db.scalar(
                        select(InstagramAccount).where(InstagramAccount.ig_user_id == str(ig["id"]))
                    )
                    if account is None:
                        account = InstagramAccount(
                            ig_user_id=str(ig["id"]),
                            username=ig.get("username", ""),
                            account_type="professional",
                        )
                        db.add(account)
                    account.username = ig.get("username", account.username)
                    account.encrypted_access_token = encrypt_token(page_token)
                    expires_in = token_data.get("expires_in")
                    account.token_expires_at = (
                        datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))
                        if expires_in else None
                    )
                    saved_count += 1
                db.commit()
            finally:
                db.close()

            if saved_count:
                message = f"Successfully connected {saved_count} Instagram professional account(s)."
                response = HTMLResponse(
                    f"<html><body><h2>Instagram accounts connected</h2><p>{message}</p><p>You can return to Insta Multi Publisher.</p></body></html>",
                    status_code=200,
                    headers=response_headers,
                )
            else:
                response = HTMLResponse(
                    "<html><body><h2>Facebook login succeeded, but no Instagram account was found.</h2><p>Check that a Creator or Business Instagram account is linked to a Facebook Page and that the login configuration grants the required Page and Instagram assets.</p></body></html>",
                    status_code=200,
                    headers=response_headers,
                )
        except (httpx.HTTPError, KeyError, ValueError, RuntimeError) as exc:
            # Do not return tokens, app secrets, or raw provider payloads to the browser.
            response = HTMLResponse(
                "<html><body><h2>Instagram connection failed</h2><p>Meta token exchange or account lookup failed. Check the Render service logs and Meta permissions, then start a new login.</p></body></html>",
                status_code=502,
                headers=response_headers,
            )

    response.delete_cookie(STATE_COOKIE, path="/auth/callback")
    return response

@app.get("/api/accounts")
def list_accounts():
    db = SessionLocal()
    try:
        accounts = db.scalars(select(InstagramAccount).order_by(InstagramAccount.id)).all()
        return {
            "accounts": [
                {
                    "id": account.id,
                    "instagram_user_id": account.ig_user_id,
                    "username": account.username,
                    "account_type": account.account_type,
                    "connected": bool(account.encrypted_access_token),
                }
                for account in accounts
            ]
        }
    finally:
        db.close()

@app.get("/config-check")
def config_check():
    encryption_key_valid = False
    if settings.token_encryption_key:
        try:
            token_cipher()
            encryption_key_valid = True
        except RuntimeError:
            encryption_key_valid = False
    return {
        "meta_app_id_configured": bool(settings.meta_app_id),
        "meta_config_id_configured": bool(settings.meta_config_id),
        "meta_app_secret_configured": bool(settings.meta_app_secret),
        "meta_redirect_uri_configured": bool(settings.meta_redirect_uri),
        "token_encryption_key_configured": encryption_key_valid,
        "login_url_enabled": bool(settings.meta_app_id and settings.meta_config_id and settings.meta_redirect_uri),
        "oauth_code_exchange_enabled": bool(settings.meta_app_id and settings.meta_app_secret and settings.meta_redirect_uri and encryption_key_valid),
        "account_listing_enabled": True,
        "publishing_enabled": False,
        "note": "OAuth code exchange, Page-linked Instagram account discovery, and encrypted Page-token storage are implemented. Publishing is not implemented yet.",
    }
}
