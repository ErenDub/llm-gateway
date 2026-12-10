# LLM Gateway & Usage Console

A FastAPI gateway that exposes an OpenAI-compatible `POST /v1/chat/completions` API on top of
KodikRouter, so the official `openai` SDK works by changing only `base_url` and `api_key`. The
gateway handles fallback across deployments itself, tracks usage and cost per API key, and comes
with a React + TypeScript console for managing keys, trying prompts and viewing usage.

## Quick start

Requirements: Python 3.11+ with [uv](https://docs.astral.sh/uv/), Node.js with npm.

```bash
cp .env.example .env   # then set KODIKROUTER_API_KEY and ADMIN_TOKEN
make install           # uv sync (backend) + npm install (frontend)
make dev-backend       # http://localhost:8000
make dev-frontend      # http://localhost:5173
```

### Run with Docker

Requirements: Docker with Compose v2.

```bash
cp .env.example .env   # then set KODIKROUTER_API_KEY and ADMIN_TOKEN
make up                # build and start Postgres + backend in the background
```

Open http://localhost:8000/docs for the API docs. Use `make logs` to follow backend logs,
`make ps` to check container status, `make db-shell` for a psql shell, and `make down` to stop.

## Database & migrations

Postgres schema is managed with Alembic (`backend/alembic/`). The database URL is read from
`DATABASE_URL` via the app settings, never from `alembic.ini`.

- The backend container runs `alembic upgrade head` on start (`backend/scripts/start.sh`), so
  `make up` always boots on the latest schema.
- `make migrate` applies migrations inside the running backend container.
- `make migration m="add foo"` autogenerates a new revision from the SQLAlchemy models (runs
  locally, so Postgres must be reachable at the `DATABASE_URL` in `.env`). Review it before
  committing.
- `make db-reset` drops the Postgres volume and starts a fresh, empty `db` service.

## Tests

```bash
make test
```

`make test` starts Postgres automatically (only the `db` container); tests use a separate
`gateway_test` database and never call the real API (upstream calls are mocked with respx).

## Architecture

TBD

## Key decisions & trade-offs

TBD

## Done / not done

TBD

## Known limitations & next steps

TBD

## Usage examples

TBD

## How I used AI tools

TBD
