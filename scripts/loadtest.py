"""Phase 12 load test: 50 concurrent stub analyses + 500 SSE subscribers.

Run against the live compose stack with the tenant concurrency cap raised
(the cap is policy, not capacity):

    TENANT_CONCURRENT_ANALYSES=100 docker compose up -d api
    .venv/bin/python scripts/loadtest.py
    docker compose up -d api   # restore the default cap

Reports create-latency percentiles, completion counts, and SSE delivery.
"""

import asyncio
import json
import statistics
import sys
import time
import uuid

import httpx

API = "http://localhost:8000"
N_ANALYSES = 50
SUBSCRIBERS_PER_ANALYSIS = 10  # 50 × 10 = 500 SSE connections
N_USERS = 10


async def register(client: httpx.AsyncClient) -> str:
    email = f"load-{uuid.uuid4().hex[:10]}@harmonycapital.dev"
    res = await client.post(f"{API}/v1/auth/register",
                            json={"email": email, "password": "loadtest-1"})
    res.raise_for_status()
    return res.json()["access_token"]


async def create_analysis(client, token, i) -> tuple[str, float]:
    t0 = time.perf_counter()
    res = await client.post(
        f"{API}/v1/analyses",
        json={"ticker": f"LD{i:03d}"},
        headers={"Authorization": f"Bearer {token}"},
    )
    latency = time.perf_counter() - t0
    if res.status_code != 202:
        raise RuntimeError(f"create failed: {res.status_code} {res.text[:100]}")
    return res.json()["id"], latency


async def subscribe(client, token, analysis_id, results) -> None:
    """One SSE subscriber; records whether it saw the terminal event."""
    got_terminal = False
    events = 0
    try:
        async with client.stream(
            "GET",
            f"{API}/v1/analyses/{analysis_id}/events",
            params={"access_token": token},
            timeout=httpx.Timeout(180, read=180),
        ) as res:
            async for line in res.aiter_lines():
                if line.startswith("event: "):
                    events += 1
                    if line[7:] in ("analysis.completed", "analysis.failed"):
                        got_terminal = True
                        break
    except Exception as exc:  # noqa: BLE001
        results["errors"].append(str(exc)[:80])
    results["subscribers_done"] += 1
    results["events_total"] += events
    if got_terminal:
        results["terminal_seen"] += 1


async def main() -> int:
    started = time.perf_counter()
    results = {"subscribers_done": 0, "terminal_seen": 0,
               "events_total": 0, "errors": []}
    limits = httpx.Limits(max_connections=600, max_keepalive_connections=600)
    async with httpx.AsyncClient(limits=limits, timeout=60) as client:
        tokens = await asyncio.gather(*(register(client) for _ in range(N_USERS)))

        creations = await asyncio.gather(
            *(create_analysis(client, tokens[i % N_USERS], i)
              for i in range(N_ANALYSES)),
            return_exceptions=True,
        )
        failures = [c for c in creations if isinstance(c, Exception)]
        created = [c for c in creations if not isinstance(c, Exception)]
        latencies = sorted(lat for _, lat in created)
        print(f"created {len(created)}/{N_ANALYSES} "
              f"(p50 {latencies[len(latencies)//2]*1000:.0f}ms, "
              f"p95 {latencies[int(len(latencies)*0.95)]*1000:.0f}ms)"
              + (f", {len(failures)} failed: {failures[0]}" if failures else ""))

        subs = [
            subscribe(client, tokens[k % N_USERS], analysis_id, results)
            for analysis_id, _ in created
            for k in range(SUBSCRIBERS_PER_ANALYSIS)
        ]
        print(f"opening {len(subs)} SSE subscriptions…")
        await asyncio.gather(*subs)

    wall = time.perf_counter() - started
    total_subs = len(created) * SUBSCRIBERS_PER_ANALYSIS
    print(json.dumps({
        "wall_seconds": round(wall, 1),
        "analyses_created": len(created),
        "sse_subscribers": total_subs,
        "subscribers_saw_terminal": results["terminal_seen"],
        "events_delivered": results["events_total"],
        "mean_events_per_subscriber": round(
            results["events_total"] / max(1, results["subscribers_done"]), 1),
        "errors": len(results["errors"]),
        "sample_errors": results["errors"][:3],
    }, indent=2))
    # ≤1% connect blips tolerated: EventSource clients auto-reconnect and
    # replay via Last-Event-ID, so a dropped accept is self-healing. (This
    # bare-httpx harness doesn't retry; the product client does.)
    tolerance = max(1, total_subs // 100)
    ok = (len(created) == N_ANALYSES
          and results["terminal_seen"] >= total_subs - tolerance
          and len(results["errors"]) <= tolerance)
    print("LOAD TEST:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
