FROM python:3.11-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

# Hard pin (VT-A policy): they release near-weekly with API-touching changes.
# Upgrades are deliberate tasks — bump the pin, replay the golden + integration
# tests, then ship. Never float this.
ARG VIBETRADING_VERSION=0.1.11
RUN uv pip install --system --no-cache "vibe-trading-ai==${VIBETRADING_VERSION}"

# Sessions, runs (run_card.json artifacts), memory, cache
VOLUME /root/.vibe-trading

EXPOSE 8000
# Internal sidecar: only the worker talks to it, Bearer-authed (compose env).
# (CLI verified in-container: the REST server subcommand is `serve`.)
CMD ["vibe-trading", "serve", "--host", "0.0.0.0", "--port", "8000"]
