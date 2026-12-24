# Backend

FastAPI service foundation.

## Local run
```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Check `/health`, `/config-check`, and open `/docs` for the API schema.

## Environment
- `DATABASE_URL`: PostgreSQL URL in production; local SQLite by default.
- `PUBLIC_BASE_URL`: public HTTPS service URL.
- `META_APP_ID`: Meta application ID.
- `META_APP_SECRET`: Meta app secret; server-side only, never commit or share it.
- `META_CONFIG_ID`: Facebook Login for Business configuration ID.
- `META_REDIRECT_URI`: exact HTTPS callback registered in Meta, e.g. `https://your-domain/auth/callback`.
- `TOKEN_ENCRYPTION_KEY`: reserved for server-side token encryption.
- `ALLOWED_ORIGINS`: comma-separated origins.

## Current Meta login status

- `GET /auth/login` builds the Facebook Login for Business URL from the saved configuration and creates a random, short-lived, HttpOnly state cookie.
- `GET /auth/callback` checks the returned state against that cookie and rejects missing or mismatched state.
- The authorization code exchange, encrypted token storage, account listing, media hosting, queue execution, and Instagram publishing are not implemented yet. Do not treat a successful Meta consent screen as a connected account until those steps are completed.
