FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

WORKDIR /srv
COPY packages/core/ packages/core/
COPY packages/engine/ packages/engine/
COPY apps/api/ apps/api/
RUN uv pip install --system --no-cache ./packages/core ./packages/engine ./apps/api

EXPOSE 8000
CMD ["uvicorn", "harmony_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
