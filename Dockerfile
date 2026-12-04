# One image serves both screens and the API. Host-agnostic: any Docker host (Render, Railway, Fly, a VM...).
# Secrets are NOT baked in: set GROQ_API_KEY, LLM_MODEL, LLM_REASONING_EFFORT, BATTLE_FIXTURE_MODE in the host.

FROM node:22-slim AS web
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# BattleRoom imports this sample plan from the repository's backend fixture tree.
COPY backend/battle/fixtures/ /app/backend/battle/fixtures/
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt ./
RUN pip install -r requirements.txt && \
    pip install "opentelemetry-api==1.45.0" "setuptools<81"
COPY backend/ backend/
COPY fixtures/ fixtures/
# Pinned, SHA-256-checked Scout weights (outside Git, fetched at build time).
RUN python backend/scout/tools/download_weights.py
COPY --from=web /app/frontend/dist frontend/dist
ENV BATTLE_FIXTURE_MODE=0 LLM_MODEL=qwen/qwen3.8-27b LLM_REASONING_EFFORT=none
# Run as an unprivileged user; only the data directory (projects, saved armies) is writable.
RUN useradd --system --no-create-home --uid 10001 orion && mkdir -p /app/data && chown -R orion /app/data
USER orion
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3   CMD python -c "import os,urllib.request as u; u.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('PORT','8000'), timeout=3)"
CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
