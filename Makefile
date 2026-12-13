.PHONY: setup seed install dev-backend dev-frontend test lint up down logs ps db-shell migrate migration db-reset

setup:
	python3 scripts/init_env.py

install:
	cd backend && uv sync
	cd frontend && npm install

dev-backend:
	cd backend && uv run uvicorn app.main:app --reload --port 8000

dev-frontend:
	cd frontend && npm run dev

test:
	docker compose up -d --wait db
	cd backend && uv run pytest

lint:
	cd backend && uv run ruff check .
	cd backend && uv run mypy app
	cd frontend && npm run lint

up:
	docker compose up --build -d

down:
	docker compose down

logs:
	docker compose logs -f backend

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
