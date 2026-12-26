# =============================================================================
# BrewKeller – Multi-Stage Single-Container Image (React Frontend + Litestar API)
# =============================================================================

# --- Stage 1: Build React / Vite Frontend ---
FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend

COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
RUN npm run build

# --- Stage 2: Python Litestar Runtime + Served SPA ---
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BREWKELLER_STATIC_DIR=/app/static \
    BREWKELLER_DATABASE_URL=sqlite+aiosqlite:////data/brewkeller.sqlite3 \
    BREWKELLER_BACKUP_BASE_DIR=/data/backups \
    BREWKELLER_AUTH_ENABLED=true \
    BREWKELLER_SEED_DEMO_DATA=false \
    FORWARDED_ALLOW_IPS="127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"

COPY backend/pyproject.toml backend/alembic.ini ./
COPY backend/src ./src
COPY backend/alembic ./alembic

RUN pip install --no-cache-dir ".[postgres,mysql]" \
    && groupadd --system brewkeller \
    && useradd --system --gid brewkeller --home-dir /app --no-create-home brewkeller \
    && mkdir -p /data /data/backups \
    && chown -R brewkeller:brewkeller /data /app

COPY --from=frontend-builder --chown=brewkeller:brewkeller /build/frontend/dist /app/static

USER brewkeller

EXPOSE 8000
VOLUME ["/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"

CMD ["uvicorn", "brewkeller.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
