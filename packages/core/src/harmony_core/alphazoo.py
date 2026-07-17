"""Alpha Zoo bridge (VT-D): catalog, applicability guard, bench client.

Verified against the pinned sidecar (0.1.11), keyless:
- GET /alpha/list → {status, alphas:[{id, zoo, theme[], universe[], nickname,
  decay_horizon, min_warmup_bars, requires_sector}], total, returned, truncated}
- POST /alpha/bench {zoo, universe, period, top} → 202 {job_id}; results via
  SSE /alpha/bench/{job_id}/stream: `progress` data {n_done,n_total,
  current_alpha_id}, `error` data {message}, `result` data {alive, reversed,
  dead, top5_by_ir:[{id, ic_mean, ir, theme, formula_latex, category}],
  dead_examples:[...]}, then `done`. /alpha/compare mirrors it.
- Universes are FIXED upstream tokens: sp500 / csi300 / btc-usdt. There is
  NO FX universe and no arbitrary-symbol-set bench — that honesty drives the
  applicability guard below; watchlist-universe benching is queued as an
  upstream contribution, not faked here.
"""

import json
import os

import httpx

# Fixed upstream universes and what they are (verified: 422 names these three)
SUPPORTED_UNIVERSES = {
    "sp500": {"asset_class": "equity", "label": "S&P 500", "cross_section": 500},
    "csi300": {"asset_class": "equity", "label": "CSI 300", "cross_section": 300},
    "btc-usdt": {"asset_class": "crypto", "label": "BTC/USDT (OKX)", "cross_section": 1},
}

# Cross-sectional factor math needs breadth; a handful of FX pairs is not a
# cross-section. (btc-usdt is a special single-asset time-series mode upstream.)
MIN_CROSS_SECTION = 30

# verified live against the pinned catalog (sums to 460)
ZOO_SIZES = {"academic": 10, "alpha101": 101, "qlib158": 154, "gtja191": 191,
             "fundamental": 4}

CATALOG_CACHE_KEY = "alphazoo:catalog"
CATALOG_TTL = 3600


def applicability_error(universe: str, watchlist_classes: set[str] | None = None) -> str | None:
    """Refuse benches that cannot make statistical sense — with an
    explanation, never a silent bad number (VT-D DoD)."""
    if universe not in SUPPORTED_UNIVERSES:
        if watchlist_classes and watchlist_classes <= {"fx", "metal"}:
            return (
                "Alpha Zoo factors are cross-sectional (rank stocks against "
                "each other); a handful of FX/metal pairs has no cross-section "
                "to rank, and the engine ships no FX universe. Bench against "
                "sp500/csi300 instead, or use signal validation for FX setups."
            )
        return (
            f"universe '{universe}' is not benchable — the engine ships fixed "
            f"universes: {', '.join(SUPPORTED_UNIVERSES)}. Arbitrary watchlist "
            "universes are queued as an upstream contribution."
        )
    return None


def bench_estimate(zoo: str | None, alpha_ids: list | None, universe: str) -> dict:
    """Pre-run cost estimate: factor count × universe weight (empirical:
    academic×sp500 ≈ 3 min, dominated by the data download)."""
    n = len(alpha_ids) if alpha_ids else ZOO_SIZES.get(zoo or "", 100)
    weight = {"sp500": 1.0, "csi300": 0.7, "btc-usdt": 0.1}.get(universe, 1.0)
    minutes = round(2 + n * 0.08 * weight, 1)
    return {"factors": n, "est_minutes": minutes}


class VTAlphaClient:
    """Sidecar alpha endpoints; failures are the caller's to absorb."""

    def __init__(self) -> None:
        self.base = os.environ.get("VIBETRADING_URL", "http://vibetrading:8000")
        self.headers = {
            "Authorization": f"Bearer {os.environ.get('VT_API_AUTH_KEY', '')}"
        }

    async def catalog(self, redis=None) -> dict:
        """Full factor catalog, redis-cached (it's static per engine pin)."""
        if redis is not None:
            cached = await redis.get(CATALOG_CACHE_KEY)
            if cached:
                return json.loads(cached)
        async with httpx.AsyncClient(timeout=30) as client:
            res = await client.get(
                f"{self.base}/alpha/list", params={"limit": 500},
                headers=self.headers,
            )
            res.raise_for_status()
            body = res.json()
        out = body.get("alphas") or []
        payload = {"alphas": out, "total": body.get("total", len(out))}
        if redis is not None:
            await redis.set(CATALOG_CACHE_KEY, json.dumps(payload), ex=CATALOG_TTL)
        return payload

    async def kickoff(self, *, kind: str, zoo: str | None, alpha_ids: list | None,
                      universe: str, period: str, top: int = 20) -> str:
        path = "/alpha/bench" if kind == "bench" else "/alpha/compare"
        body = (
            {"zoo": zoo, "universe": universe, "period": period, "top": top}
            if kind == "bench"
            else {"alpha_ids": alpha_ids, "universe": universe, "period": period}
        )
        async with httpx.AsyncClient(timeout=30) as client:
            res = await client.post(f"{self.base}{path}", json=body,
                                    headers=self.headers)
            res.raise_for_status()
            return str(res.json()["job_id"])

    async def stream(self, kind: str, job_id: str):
        """Yield (event, data_dict) tuples from the job's SSE stream."""
        path = f"/alpha/{'bench' if kind == 'bench' else 'compare'}/{job_id}/stream"
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream(
                "GET", f"{self.base}{path}", headers=self.headers,
                timeout=httpx.Timeout(1800, connect=15),
            ) as res:
                res.raise_for_status()
                event = "message"
                async for line in res.aiter_lines():
                    line = line.strip()
                    if line.startswith("event:"):
                        event = line.split(":", 1)[1].strip()
                    elif line.startswith("data:"):
                        try:
                            data = json.loads(line.split(":", 1)[1].strip())
                        except (ValueError, IndexError):
                            data = {}
                        yield event, data
                        if event == "done":
                            return
