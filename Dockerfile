# Production image: the web app and the API in ONE container, so sign-in cookies stay on one address.
# (For day-to-day development use docker-compose.yml instead; it has its own Dockerfiles.)
# Build from the project root:  docker build -t datalager .

# ---- 1. Build the web app ----
FROM node:22-alpine AS web
WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web ./
RUN npm run build

# ---- 2. The API, with the built web app inside ----
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    STATIC_DIR=/app/static
WORKDIR /app

COPY apps/api/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY apps/api/app ./app
# The importer reads its column mapping from the command-line loader.
COPY apps/ingest ./ingest_src
COPY db/init/01_schema.sql ./db/01_schema.sql
# Made-up sample data only. Your own CSV exports (data/) are never copied into an image (see .dockerignore).
COPY demo-data ./demo-data
COPY --from=web /web/dist ./static

# Run as an ordinary user, not root.
RUN useradd --create-home --uid 10001 appuser && chown -R appuser /app
USER appuser

EXPOSE 8000
# $PORT is set by the host (Render uses 10000); 8000 otherwise. The proxy flags make the visitor's real address
# visible, which the sign-in rate limit needs.
CMD ["sh", "-c", "python -m app.bootstrap && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
