.PHONY: setup seed install dev-backend dev-frontend test test-backend test-frontend lint up down logs logs-frontend open ps db-shell migrate migration db-reset sdk-smoke

setup:
	python3 scripts/init_env.py

install:
	cd backend && uv sync
	cd frontend && npm install

dev-backend:
	cd backend && uv run uvicorn app.main:app --reload --port 8000

dev-frontend:
	cd frontend && npm run dev

test: test-backend test-frontend

test-backend:
	docker compose up -d --wait db
	cd backend && uv run pytest

test-frontend:
	cd frontend && npm test -- --run

# Live check against a RUNNING gateway (real, billed upstream calls; not part of `make test`).
# Run `source scripts/dev-env.sh` first, or pass KEY=... . GATEWAY_URL overrides the address.
sdk-smoke:
	@cd backend && GATEWAY_KEY="$(KEY)" uv run python -m scripts.sdk_smoke

lint:
	cd backend && uv run ruff check .
	cd backend && uv run mypy app
	cd frontend && npm run lint

up:
	docker compose up --build -d

down:
	docker compose down

logs:
	docker compose logs -f backend frontend

logs-frontend:
	docker compose logs -f frontend

open:
	@echo "Console: http://localhost:5173"
	@echo "API:     http://localhost:8000"

ps:
	docker compose ps

# Local alternative (backend not in Docker): cd backend && uv run python -m scripts.seed $(ARGS)
seed:
	docker compose exec backend python -m scripts.seed $(ARGS)

db-shell:
	docker compose exec db psql -U gateway -d gateway

migrate:
	docker compose exec backend alembic upgrade head

migration:
	cd backend && uv run alembic revision --autogenerate -m "$(m)"

db-reset:
	docker compose down -v && docker compose up -d db
