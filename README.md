# LLM Gateway & Usage Console

A FastAPI gateway that exposes an OpenAI-compatible `POST /v1/chat/completions` API on top of
KodikRouter, so the official `openai` SDK works by changing only `base_url` and `api_key`. The
gateway handles fallback across deployments itself, tracks usage and cost per API key, and comes
with a React + TypeScript console for managing keys, trying prompts and viewing usage.

## Quick start

Requirements: Docker with Compose v2, `make` and Python 3.9+ (`python3`).

1. Create `.env`:

   ```bash
   make setup
   ```

   This creates `.env` from `.env.example`, generates `ADMIN_TOKEN` and `KEY_PEPPER`, and prints
   the admin token. `.env` holds secrets and is never committed.

2. Edit `.env` and set `KODIKROUTER_API_KEY`.

3. Build and start Postgres and the backend in the background:

   ```bash
   make up
   ```

4. Create a demo API key:

   ```bash
   make seed                  # use `make seed ARGS=--rotate` to replace the key
   ```

   The demo key is only shown once, when it is created, so copy it right away. If you lose it,
   rotate it.

5. Try it with the curl or `openai` SDK example that `make seed` printed.

Open http://localhost:8000/docs for the API docs. Use `make logs` to follow backend logs,
`make ps` to check container status, `make db-shell` for a psql shell, and `make down` to stop.

### Run locally without Docker

Requirements: Python 3.11+ with [uv](https://docs.astral.sh/uv/), Node.js with npm, and a
Postgres server reachable at the `DATABASE_URL` in `.env`. Do steps 1 and 2 above, then:

```bash
make install                                # uv sync (backend) + npm install (frontend)
(cd backend && uv run alembic upgrade head) # create or update the database schema
make dev-backend                            # http://localhost:8000
```

In other terminals:

```bash
(cd backend && uv run python -m scripts.seed) # add --rotate to replace the key
make dev-frontend                             # http://localhost:5173
```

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

## Model catalog

The models clients can request live in `backend/catalog.yaml` (path set by `CATALOG_PATH`,
relative to `backend/`). It is loaded and validated at startup; if it is invalid, the app refuses
to start. Each key under `models` is a public alias that clients send as `model`:

```yaml
models:
  fast-chat:
    description: "Cheap and fast chat for everyday use"
    deployments:
      - name: fast-chat.qwen-flash      # unique across the whole catalog
        provider: kodikrouter
        model_id: qwen/qwen3.5-flash-02-23
        input_price_per_1m: "0.065"     # USD per 1M tokens, quoted
        output_price_per_1m: "0.26"
```

Deployment order is fallback order: the first deployment is primary, the rest are tried in turn.

| Alias           | Vendors, in fallback order       |
| --------------- | -------------------------------- |
| `smart-chat`    | Anthropic → OpenAI → Google      |
| `fast-chat`     | Qwen → NVIDIA → Google           |
| `balanced-chat` | Mistral → xAI → DeepSeek         |

Use `fast-chat` for development; it costs fractions of a cent per request.

Prices are quoted strings, parsed as `Decimal`. They were copied from KodikRouter's
`GET /v1/catalog/models` on 2026-12-10 and are estimates; automatic price sync is a planned extra.

Validation rules:

- Alias and deployment names match `^[a-z0-9][a-z0-9._-]*$`; deployment names are unique.
- Every alias has at least one deployment.
- Prices must be quoted, non-negative and finite (`3.00` or `3` unquoted is rejected).
- `kodikrouter/auto` is rejected: fallback is done by the gateway.
- `model_id`s starting with `~` (moving aliases) or ending in `:batch` (batch-only) are rejected.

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
