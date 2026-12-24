import hmac
import time
from typing import Literal

import httpx
from cryptography.fernet import Fernet
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from .config import settings
from .db import SessionLocal
from .models import InstagramAccount

router = APIRouter(prefix="/api", tags=["publishing"])
GRAPH_BASE = "https://graph.facebook.com/v27.0"


class PublishRequest(BaseModel):
    account_ids: list[int] = Field(min_length=1, max_length=20)
    media_type: Literal["photo", "reel", "carousel"]
    media_urls: list[str] = Field(min_length=1, max_length=10)
    caption: str = Field(default="", max_length=2200)
    confirm_publish: bool


def _decrypt_token(value: str) -> str:
    if not settings.token_encryption_key:
        raise RuntimeError("Token encryption is not configured")
    return Fernet(settings.token_encryption_key.encode("utf-8")).decrypt(value.encode("utf-8")).decode("utf-8")


def _meta_post(path: str, data: dict) -> dict:
    response = httpx.post(f"{GRAPH_BASE}/{path.lstrip('/')}", data=data, timeout=90.0)
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if response.is_error or not isinstance(payload, dict) or payload.get("error"):
        error = payload.get("error", {}) if isinstance(payload, dict) else {}
        message = error.get("message", "Meta API request failed")
        raise RuntimeError(str(message)[:400])
    return payload


def _wait_for_video(container_id: str, token: str) -> None:
    for _ in range(24):
        response = httpx.get(
            f"{GRAPH_BASE}/{container_id}",
            params={"fields": "status_code,status", "access_token": token},
            timeout=30.0,
        )
        response.raise_for_status()
        data = response.json()
        status = data.get("status_code")
        if status == "FINISHED":
            return
        if status == "ERROR" or status == "EXPIRED":
            raise RuntimeError("Instagram could not process the video")
        time.sleep(5)
    raise RuntimeError("Instagram video processing timed out; check the container before retrying")


def _publish_one(ig_user_id: str, token: str, kind: str, urls: list[str], caption: str) -> str:
    if kind == "photo":
        if len(urls) != 1:
            raise ValueError("A photo post requires exactly one image URL")
        container = _meta_post(f"{ig_user_id}/media", {
            "image_url": urls[0], "caption": caption, "access_token": token,
        })
        creation_id = container["id"]
    elif kind == "reel":
        if len(urls) != 1:
            raise ValueError("A Reel requires exactly one video URL")
        container = _meta_post(f"{ig_user_id}/media", {
            "media_type": "REELS", "video_url": urls[0], "caption": caption,
            "share_to_feed": "true", "access_token": token,
        })
        creation_id = container["id"]
        _wait_for_video(creation_id, token)
    else:
        if not 2 <= len(urls) <= 10:
            raise ValueError("A carousel requires between 2 and 10 media URLs")
        children = []
        for url in urls:
            child = _meta_post(f"{ig_user_id}/media", {
                "image_url": url, "is_carousel_item": "true", "access_token": token,
            })
            children.append(child["id"])
        parent = _meta_post(f"{ig_user_id}/media", {
            "media_type": "CAROUSEL", "children": ",".join(children),
            "caption": caption, "access_token": token,
        })
        creation_id = parent["id"]

    published = _meta_post(f"{ig_user_id}/media_publish", {
        "creation_id": creation_id, "access_token": token,
    })
    return str(published["id"])


@router.post("/publish")
def publish(request: PublishRequest, x_publish_key: str | None = Header(default=None)):
    configured_key = settings.publish_api_key
    if not configured_key or not x_publish_key or not hmac.compare_digest(x_publish_key, configured_key):
        raise HTTPException(status_code=401, detail="Publishing test endpoint is not authorized")
    if not request.confirm_publish:
        raise HTTPException(status_code=400, detail="Explicit publish confirmation is required")
    if request.media_type == "photo" and len(request.media_urls) != 1:
        raise HTTPException(status_code=400, detail="A photo post requires one image URL")
    if request.media_type == "reel" and len(request.media_urls) != 1:
        raise HTTPException(status_code=400, detail="A Reel requires one video URL")
    if request.media_type == "carousel" and not 2 <= len(request.media_urls) <= 10:
        raise HTTPException(status_code=400, detail="A carousel requires 2 to 10 image URLs")
    for url in request.media_urls:
        if not url.startswith("https://"):
            raise HTTPException(status_code=400, detail="All media URLs must use HTTPS")

    db = SessionLocal()
    try:
        accounts = db.scalars(
            select(InstagramAccount).where(InstagramAccount.id.in_(request.account_ids))
        ).all()
        by_id = {account.id: account for account in accounts}
        missing = [account_id for account_id in request.account_ids if account_id not in by_id]
        if missing:
            raise HTTPException(status_code=404, detail={"missing_account_ids": missing})
        results = []
        for account_id in request.account_ids:
            account = by_id[account_id]
            try:
                if not account.encrypted_access_token:
                    raise RuntimeError("Instagram account has no stored access token")
                token = _decrypt_token(account.encrypted_access_token)
                media_id = _publish_one(
                    account.ig_user_id, token, request.media_type,
                    request.media_urls, request.caption,
                )
                results.append({
                    "account_id": account.id,
                    "username": account.username,
                    "status": "published",
                    "instagram_media_id": media_id,
                })
            except Exception as exc:
                results.append({
                    "account_id": account.id,
                    "username": account.username,
                    "status": "failed",
                    "error": str(exc)[:400],
                })
        return {"results": results}
    finally:
        db.close()
