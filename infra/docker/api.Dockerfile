FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

# Tesseract binary for the Strategy Ingestion Hub's OCR adapter (SIH-A).
# pytesseract shells out to this; extracts strategy TEXT off a screenshot.
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
COPY packages/core/ packages/core/
COPY packages/engine/ packages/engine/
COPY apps/api/ apps/api/
COPY infra/migrations/ infra/migrations/
RUN uv pip install --system --no-cache ./packages/core ./packages/engine ./apps/api

EXPOSE 8000
# Apply schema, then serve. Alembic is idempotent; concurrent replicas race on
# the version table harmlessly (advisory lock added when replicas > 1 matters).
CMD ["sh", "-c", "alembic -c infra/migrations/alembic.ini upgrade head && exec uvicorn harmony_api.main:app --host 0.0.0.0 --port 8000"]
