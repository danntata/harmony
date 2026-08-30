.PHONY: test test-py test-web up down logs skeleton-check healthcheck scan-secrets

test: test-py test-web

test-py:
	.venv/bin/python -m pytest packages/engine/tests packages/core/tests -q

test-web:
	cd apps/web && npx -y pnpm@9 build

up:
	HARMONY_SOURCE_FP=$$(bash scripts/source-fingerprint.sh) docker compose up --build -d

# Is the stack serving THIS working tree? skeleton-check proves one happy path;
# this catches crashloops, un-recreated containers, and images built from other
# source — including a build that failed while the old image kept serving.
healthcheck:
	@bash scripts/healthcheck.sh

scan-secrets:
	@bash scripts/scan-secrets.sh

down:
	docker compose down

logs:
	docker compose logs -f api worker

# Rule 5 of TASKS.md: the walking skeleton must always work.
# Registers a fresh throwaway user each run so daily rate limits on shared
# accounts can't false-alarm the check.
skeleton-check:
	@curl -sf http://localhost:8000/healthz > /dev/null && echo "api: ok" || (echo "api: DOWN" && exit 1)
	@EMAIL="skel-$$(date +%s)@harmonycapital.dev" && \
	TOKEN=$$(curl -sf -X POST http://localhost:8000/v1/auth/register -H 'Content-Type: application/json' \
	  -d "{\"email\":\"$$EMAIL\",\"password\":\"skeleton-pw-1\"}" \
	  | python3 -c 'import json,sys;print(json.load(sys.stdin)["access_token"])') && \
	ID=$$(curl -sf -X POST http://localhost:8000/v1/analyses -H "Authorization: Bearer $$TOKEN" \
	  -H 'Content-Type: application/json' -d '{"ticker":"SKEL"}' \
	  | python3 -c 'import json,sys;print(json.load(sys.stdin)["id"])') && \
	curl -sf -N --max-time 60 "http://localhost:8000/v1/analyses/$$ID/events?access_token=$$TOKEN" \
	  | grep -q 'event: analysis.completed' && echo "skeleton: auth + stub stream ok"

seed:
	docker compose exec api python -m harmony_api.seed

# Pre-deployment release gate (TASKS: run before Phase 13).
# Order: unit → rebuild worker (completed_at fix ships) → every integration
# suite (incl. sidecar chaos + terminal auth + operator guardrail) → the gate
# matrix/chaos/security file. Alpha suite included: it runs a real ~4 min
# sp500 bench.
release-gate:
	.venv/bin/python -m pytest packages/core/tests packages/engine/tests -q
	HARMONY_SOURCE_FP=$$(bash scripts/source-fingerprint.sh) docker compose build worker worker-validation api web operator-api fincept
	HARMONY_SOURCE_FP=$$(bash scripts/source-fingerprint.sh) docker compose up -d
	@echo "waiting for the stack to be genuinely ready (not a blind sleep)..."
	@until curl -sf http://localhost:8000/healthz > /dev/null; do sleep 2; done
	@until docker compose exec -T worker python -c "import urllib.request;urllib.request.urlopen('http://vibetrading:8000/health')" > /dev/null 2>&1; do sleep 3; done
	@until curl -sf http://localhost:3000 > /dev/null; do sleep 2; done
	@sleep 5
	@# test_admin_flow logs in as the seeded admin and asserts 200, so on a
	@# clean machine the gate died at its first admin fixture. Idempotent.
	$(MAKE) seed
	HARMONY_INTEGRATION=1 .venv/bin/python -m pytest apps/api/tests -q --ignore=apps/api/tests/test_real_smoke.py
	$(MAKE) skeleton-check
	@echo "RELEASE GATE: PASS"

# First-credits ritual: run one real analysis + extraction against LIVE
# providers and assert the parser contracts. Run this the day you add credits.
# Needs ENGINE_MODE=real (+ EXTRACTION_MODE=real for the extraction check) and
# real keys in .env; costs real money.
real-smoke:
	@echo "real-smoke: one real analysis + extraction against live providers (costs money)"
	HARMONY_REAL_SMOKE=1 HARMONY_INTEGRATION=1 .venv/bin/python -m pytest apps/api/tests/test_real_smoke.py -q -s
