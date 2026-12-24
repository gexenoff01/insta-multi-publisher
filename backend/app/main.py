import secrets
import hmac
from html import escape
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet
from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select

from .config import settings
from .db import Base, engine, SessionLocal
from .models import InstagramAccount
from . import models  # noqa: F401
from .publishing import router as publishing_router

STATE_COOKIE = "insta_oauth_state"
GRAPH_API_VERSION = "v27.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_API_VERSION}"
REQUIRED_PERMISSIONS = {"instagram_basic", "instagram_content_publish"}

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(title=settings.app_name, version="0.3.1", lifespan=lifespan)
from .review_demo import router as review_demo_router
app.include_router(review_demo_router)
app.include_router(publishing_router)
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
    if not isinstance(data, dict) or "error" in data:
        raise RuntimeError("Meta Graph API returned an error")
    return data

@app.get("/")
def root():
    return {"name": settings.app_name, "status": "running", "version": "0.3.1"}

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
            # Facebook Login for Business OAuth returns a user access token.
            # Exchange it for a long-lived token before looking up Pages.
            token_data = graph_get("oauth/access_token", {
                "client_id": settings.meta_app_id,
                "client_secret": settings.meta_app_secret,
                "redirect_uri": settings.meta_redirect_uri,
                "code": code,
            })
            user_token = token_data["access_token"]
            long_lived_data = graph_get("oauth/access_token", {
                "grant_type": "fb_exchange_token",
                "client_id": settings.meta_app_id,
                "client_secret": settings.meta_app_secret,
                "fb_exchange_token": user_token,
            })
            user_token = long_lived_data.get("access_token", user_token)

            permissions_data = graph_get("me/permissions", {
                "access_token": user_token,
            })
            granted = {
                item.get("permission")
                for item in permissions_data.get("data", [])
                if item.get("status") == "granted"
            }
            missing_permissions = REQUIRED_PERMISSIONS - granted
            if missing_permissions:
                raise RuntimeError("Required Instagram permissions were not granted")

            pages_data = graph_get("me/accounts", {
                "fields": "id,name,access_token,instagram_business_account{id,username}",
                "access_token": user_token,
            })
            instagram_accounts = []
            page_rows = []
            for page in pages_data.get("data", []):
                linked_ig = page.get("instagram_business_account") or {}
                page_rows.append(
                    "<li><strong>" + escape(str(page.get("name") or "Facebook Page")) +
                    "</strong><br>Page ID: " + escape(str(page.get("id") or "—")) +
                    (("<br>Instagram: @" + escape(str(linked_ig.get("username") or linked_ig.get("id"))))
                     if linked_ig else "<br><span>Instagram professional account not shared or not linked</span>") +
                    "</li>"
                )
                ig = page.get("instagram_business_account")
                page_token = page.get("access_token")
                if ig and ig.get("id") and page_token:
                    instagram_accounts.append({
                        "id": str(ig["id"]),
                        "username": ig.get("username") or page.get("name", ""),
                        "access_token": page_token,
                    })
            if not instagram_accounts:
                page_list = "<ul>" + "".join(page_rows) + "</ul>" if page_rows else "<p>No Pages were returned by Meta.</p>"
                response = HTMLResponse(
                    "<html><body><h2>Facebook Login successful</h2><p>Meta returned the following Pages through pages_show_list:</p>" +
                    page_list +
                    "<p>No linked Instagram professional account was shared in this login. Check the Page-to-Instagram connection and selected assets in the Meta configuration.</p></body></html>",
                    status_code=200,
                    headers=response_headers,
                )
            else:
                db = SessionLocal()
                try:
                    for ig in instagram_accounts:
                        if not ig.get("id"):
                            continue
                        account = db.scalar(
                            select(InstagramAccount).where(
                                InstagramAccount.ig_user_id == str(ig["id"])
                            )
                        )
                        if account is None:
                            account = InstagramAccount(
                                ig_user_id=str(ig["id"]),
                                username=ig.get("username", ""),
                                account_type="professional",
                            )
                            db.add(account)
                        account.username = ig.get("username", account.username)
                        account.encrypted_access_token = encrypt_token(ig["access_token"])
                        # Page-token expiry is not assumed; validate on API use.
                    db.commit()
                finally:
                    db.close()

                count = len([x for x in instagram_accounts if x.get("id")])
                page_list = "<ul>" + "".join(page_rows) + "</ul>" if page_rows else "<p>No Pages were returned by Meta.</p>"
                response = HTMLResponse(
                    "<html><body><h2>Facebook Login successful</h2><p>Meta returned the following Pages through pages_show_list:</p>" +
                    page_list +
                    f"<p>Instagram professional accounts discovered: {count}.</p><p>You can return to Insta Multi Publisher.</p></body></html>",
                    status_code=200,
                    headers=response_headers,
                )
        except (httpx.HTTPError, KeyError, ValueError, RuntimeError):
            # Never expose tokens, app secrets, or raw provider responses.
            response = HTMLResponse(
                "<html><body><h2>Instagram connection failed</h2><p>Meta authorization or account lookup failed. Check the Render service logs and the permissions and Instagram assets selected in the Meta configuration, then start a new login.</p></body></html>",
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
        "publishing_enabled": bool(settings.publish_api_key),
        "note": "Photo, Reel, and image-carousel publishing endpoints are available behind a server-side test key; production user authentication and media hosting are still required.",
    }
