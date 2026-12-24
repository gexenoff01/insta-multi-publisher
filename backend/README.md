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

Check `/health` and open `/docs` for the API schema.

## Environment
- `DATABASE_URL`: PostgreSQL URL in production; local SQLite by default.
- `PUBLIC_BASE_URL`: public HTTPS service URL.
- `META_APP_ID`, `META_APP_SECRET`, `META_REDIRECT_URI`: Meta configuration; never commit secrets.
- `TOKEN_ENCRYPTION_KEY`: reserved for server-side token encryption.
- `ALLOWED_ORIGINS`: comma-separated origins.

OAuth, token encryption, media hosting, queue execution, and Instagram publishing are not implemented yet.
