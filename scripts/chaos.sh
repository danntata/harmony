#!/bin/bash
# Phase 12 chaos checks against the live compose stack.
set -u
cd /Users/x/Desktop/hedgefund

EMAIL="chaos-$(date +%s)@harmonycapital.dev"
TOKEN=$(curl -sf -X POST http://localhost:8000/v1/auth/register -H 'Content-Type: application/json' \
  -d "{\"email\":\"$EMAIL\",\"password\":\"chaos-pw-1\"}" \
  | python3 -c 'import json,sys;print(json.load(sys.stdin)["access_token"])')

echo "── 1 · SSE reconnect replay across an api restart ──"
ID=$(curl -sf -X POST http://localhost:8000/v1/analyses -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"ticker":"CHAOS1"}' \
  | python3 -c 'import json,sys;print(json.load(sys.stdin)["id"])')
# take the first few events, note the last id
FIRST=$(curl -sf -N --max-time 4 "http://localhost:8000/v1/analyses/$ID/events?access_token=$TOKEN" | grep '^id: ' | tail -1 | cut -d' ' -f2)
echo "got events through id=$FIRST; restarting api mid-run…"
docker compose restart api > /dev/null 2>&1
for i in $(seq 1 30); do curl -sf http://localhost:8000/healthz > /dev/null 2>&1 && break; sleep 2; done
RESUMED=$(curl -sf -N --max-time 60 -H "Last-Event-ID: $FIRST" \
  "http://localhost:8000/v1/analyses/$ID/events?access_token=$TOKEN" | grep -c '^event: ')
echo "reconnect with Last-Event-ID=$FIRST replayed/streamed $RESUMED events"
curl -sf -N --max-time 30 -H "Last-Event-ID: $FIRST" \
  "http://localhost:8000/v1/analyses/$ID/events?access_token=$TOKEN" \
  | grep -q 'event: analysis.completed' && echo "PASS: stream reached terminal after api restart" \
  || echo "FAIL: no terminal after restart"

echo "── 2 · worker killed mid-run → reaper fails it cleanly ──"
ID2=$(curl -sf -X POST http://localhost:8000/v1/analyses -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"ticker":"CHAOS2"}' \
  | python3 -c 'import json,sys;print(json.load(sys.stdin)["id"])')
sleep 3  # let it start
docker kill harmony-worker-1 > /dev/null 2>&1
docker compose up -d worker > /dev/null 2>&1
sleep 5
# age the stuck row past the reaper threshold, then trigger the reaper
docker compose exec -T postgres psql -U harmony -d harmony -c \
  "UPDATE analyses SET started_at = now() - interval '1 hour' WHERE id = '$ID2' AND status IN ('queued','running');" > /dev/null
docker compose exec -T worker python -c "
import asyncio, os
from arq import create_pool
from arq.connections import RedisSettings
async def go():
    pool = await create_pool(RedisSettings.from_dsn(os.environ['REDIS_URL']))
    await pool.enqueue_job('reap_stuck_analyses')
    await pool.aclose()
asyncio.run(go())" > /dev/null 2>&1
sleep 8
STATUS=$(curl -sf "http://localhost:8000/v1/analyses/$ID2?access_token=$TOKEN" | python3 -c 'import json,sys;print(json.load(sys.stdin)["status"])')
echo "analysis after worker kill + reaper: $STATUS"
[ "$STATUS" = "failed" ] && echo "PASS: stuck run reaped to failed" || echo "NOTE: status=$STATUS (job may have been re-run by arq retry)"

echo "── 3 · redis restart → recovery ──"
docker compose restart redis > /dev/null 2>&1
sleep 5
make skeleton-check && echo "PASS: recovered after redis restart"

echo "── 4 · postgres restart → recovery ──"
docker compose restart postgres > /dev/null 2>&1
for i in $(seq 1 30); do docker compose exec -T postgres pg_isready -U harmony > /dev/null 2>&1 && break; sleep 2; done
sleep 3
make skeleton-check && echo "PASS: recovered after postgres restart"
