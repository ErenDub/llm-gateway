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

3. Build and start Postgres, the backend and the console in the background:

   ```bash
   make up
   ```

4. Create a demo API key:

   ```bash
   make seed                  # use `make seed ARGS=--rotate` to replace the key
   ```

   The demo key is only shown once, when it is created, so copy it right away. If you lose it,
   rotate it.

5. Open http://localhost:5173 and log in with the `ADMIN_TOKEN` that `make setup` printed (it is
   also in `.env`). To call the API directly, use the curl or `openai` SDK example that
   `make seed` printed.

Open http://localhost:8000/docs for the API docs. Use `make logs` to follow backend and console
logs, `make ps` to check container status, `make db-shell` for a psql shell, and `make down` to
stop.

### Services

| Service  | Address               | What it is                                                                                   |
| -------- | --------------------- | -------------------------------------------------------------------------------------------- |
| Console  | http://localhost:5173 | nginx serving the React build and proxying `/v1`, `/admin` and `/healthz` to the backend     |
| API      | http://localhost:8000 | The FastAPI gateway                                                                          |
| Postgres | localhost:5432        | Database                                                                                     |

nginx proxies the API so that the console and API share one origin (no CORS), with response
buffering off so that streamed (SSE) tokens reach the browser as they arrive.

### Development mode

Run the backend and the Vite dev server on your machine, with reload on changes.

Requirements: Python 3.11+ with [uv](https://docs.astral.sh/uv/), Node.js with npm, and a
Postgres server reachable at the `DATABASE_URL` in `.env`. Do steps 1 and 2 above.

The dev servers use the same ports as the containers (8000 and 5173), so if you ran `make up`,
stop the console and backend containers first; Postgres keeps running:

```bash
docker compose stop frontend backend
```

Then:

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

- **SDK retries stack on gateway fallback.** The `openai` SDK retries 429 and 5xx responses by
  default (`max_retries=2`), and each retry runs the gateway's whole fallback chain again. With
  three deployments, one call can become up to nine upstream attempts, recorded as three
  requests. Pass `max_retries=0` to the client to leave retrying to the gateway.

## Usage examples

The gateway speaks the OpenAI API, so existing clients change only the base URL and the API key.
The examples expect the backend on port 8000 and a gateway key in `$KEY` (from `make seed`, or
`source scripts/dev-env.sh`).

### curl

```bash
curl http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer $KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "fast-chat", "messages": [{"role": "user", "content": "Hello!"}]}'
```

Streaming (`-N` stops curl from buffering the events):

```bash
curl -N http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer $KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "fast-chat", "stream": true, "stream_options": {"include_usage": true},
       "messages": [{"role": "user", "content": "Hello!"}]}'
```

### openai Python SDK

```python
import os

from openai import OpenAI

# Only base_url and api_key differ from calling OpenAI directly.
client = OpenAI(base_url="http://localhost:8000/v1", api_key=os.environ["KEY"])
messages = [{"role": "user", "content": "Hello!"}]

# Non-streaming
reply = client.chat.completions.create(model="fast-chat", messages=messages)
print(reply.choices[0].message.content)

# Streaming
stream = client.chat.completions.create(model="fast-chat", messages=messages, stream=True)
for chunk in stream:
    if chunk.choices and chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="", flush=True)
print()
```

### Live SDK check

With the gateway running, this runs the SDK against it (models, chat, streaming, unknown model).
It makes real, billed upstream calls:

```bash
source scripts/dev-env.sh   # exports KEY; or: make sdk-smoke KEY=<gateway key>
make sdk-smoke
```

## How I used AI tools

TBD
