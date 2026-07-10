FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

ARG ENGINE_REAL=0

WORKDIR /srv
COPY packages/core/ packages/core/
COPY packages/engine/ packages/engine/
COPY apps/worker/ apps/worker/
RUN uv pip install --system --no-cache ./packages/core ./packages/engine ./apps/worker

# Real engine (TradingAgents) is opt-in: heavy deps + needs git for the VCS pin.
RUN if [ "$ENGINE_REAL" = "1" ]; then \
      apt-get update && apt-get install -y --no-install-recommends git \
      && uv pip install --system --no-cache "./packages/engine[real]" \
      && apt-get purge -y git && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*; \
    fi

CMD ["arq", "harmony_worker.main.WorkerSettings"]
