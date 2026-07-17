# Harmony Operator API (FIN-B): MCP surface for the Fincept command deck.
# Read + judge, never execute — the tool surface is release-gate-tested.
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

WORKDIR /src
COPY packages/core packages/core
COPY apps/operator-api apps/operator-api
RUN uv pip install --system --no-cache ./packages/core ./apps/operator-api

EXPOSE 9100
# Internal network only (compose publishes nothing).
CMD ["uvicorn", "harmony_operator.server:app", "--host", "0.0.0.0", "--port", "9100"]
