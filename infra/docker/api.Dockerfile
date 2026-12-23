FROM node:24.24.0-bookworm-slim AS web-build

WORKDIR /src
COPY package.json package-lock.json ./
COPY apps/web/package.json apps/web/package.json
COPY packages/api-client/package.json packages/api-client/package.json
COPY packages/avatar-engine/package.json packages/avatar-engine/package.json
COPY packages/board/package.json packages/board/package.json
RUN npm ci --ignore-scripts
COPY apps/web apps/web
COPY packages packages
COPY libs libs
COPY content content
RUN npm run build --workspace web

FROM python:3.13.18-slim-bookworm AS runtime

ENV APP_BASE_URL=http://127.0.0.1:8000 \
    API_BASE_URL=http://127.0.0.1:8000 \
    COMPANION_DATA_DIR=/data \
    PYTHONPATH=/app/services/api \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY services/api/requirements.lock /tmp/requirements.lock
RUN (test -d /usr/share/zoneinfo || (apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/*)) \
    && python -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r /tmp/requirements.lock \
    && useradd --create-home --uid 10001 companion \
    && install -d -o companion -g companion /data

# Whole folders: the app reads its content while it runs, so a list of parts would miss new ones.
COPY services/api/app services/api/app
COPY libs libs
COPY content content
COPY assets assets
COPY --from=web-build /src/apps/web/dist apps/web/dist

USER companion
EXPOSE 8000
VOLUME ["/data"]
HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=12 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).read()"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
