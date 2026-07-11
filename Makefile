.PHONY: test test-py test-web up down logs skeleton-check

test: test-py test-web

test-py:
	.venv/bin/python -m pytest packages/engine/tests packages/core/tests -q

test-web:
	cd apps/web && npx -y pnpm@9 build

up:
	docker compose up --build -d

down:
	docker compose down

logs:
	docker compose logs -f api worker

# Rule 5 of TASKS.md: the walking skeleton must always work.
# Uses the seeded admin (make seed) since all endpoints require auth.
skeleton-check:
	@curl -sf http://localhost:8000/healthz > /dev/null && echo "api: ok" || (echo "api: DOWN" && exit 1)
	@TOKEN=$$(curl -sf -X POST http://localhost:8000/v1/auth/login -H 'Content-Type: application/json' \
	  -d '{"email":"admin@harmonycapital.dev","password":"harmony-admin-1"}' \
	  | python3 -c 'import json,sys;print(json.load(sys.stdin)["access_token"])') && \
	ID=$$(curl -sf -X POST http://localhost:8000/v1/analyses -H "Authorization: Bearer $$TOKEN" \
	  -H 'Content-Type: application/json' -d '{"ticker":"SKEL"}' \
	  | python3 -c 'import json,sys;print(json.load(sys.stdin)["id"])') && \
	curl -sf -N --max-time 60 "http://localhost:8000/v1/analyses/$$ID/events?access_token=$$TOKEN" \
	  | grep -q 'event: analysis.completed' && echo "skeleton: auth + stub stream ok"

seed:
	docker compose exec api python -m harmony_api.seed
