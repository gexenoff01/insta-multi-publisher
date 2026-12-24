from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .config import settings
from .db import Base, engine
from . import models  # noqa: F401

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
if settings.allowed_origins:
    app.add_middleware(CORSMiddleware, allow_origins=[x.strip() for x in settings.allowed_origins.split(",") if x.strip()], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

@app.get("/")
def root():
    return {"name": settings.app_name, "status": "starting", "version": "0.1.0"}

@app.get("/health")
def health():
    return {"ok": True, "environment": settings.environment}

@app.get("/config-check")
def config_check():
    return {"meta_app_id_configured": bool(settings.meta_app_id), "meta_app_secret_configured": bool(settings.meta_app_secret), "meta_redirect_uri_configured": bool(settings.meta_redirect_uri), "token_encryption_key_configured": bool(settings.token_encryption_key), "oauth_enabled": False, "publishing_enabled": False, "note": "Meta OAuth and publishing remain disabled until the exact Unified Login flow and permissions are verified."}
