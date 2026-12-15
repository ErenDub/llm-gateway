# LLM Gateway & Usage Console

![CI](https://github.com/ErenDub/llm-gateway/actions/workflows/ci.yml/badge.svg)

An OpenAI-compatible gateway (FastAPI) in front of KodikRouter, with fallback across model
deployments done by the gateway itself. It tracks usage and `Decimal` cost per API key, supports
streaming and fault injection, and comes with a React + TypeScript console (API keys, playground,
usage dashboard). The official `openai` SDK works by changing only `base_url` and `api_key`, with
a gateway alias such as `fast-chat` as the `model`.

## Table of contents

- [Quick start](#quick-start)
- [Services & URLs](#services--urls)
- [Usage examples](#usage-examples)
- [Demo: watch fallback happen](#demo-watch-fallback-happen)
- [Architecture](#architecture)
- [Key decisions & trade-offs](#key-decisions--trade-offs)
- [Notable libraries](#notable-libraries)
- [Testing](#testing)
- [API reference](#api-reference)
- [What's done / what's not](#whats-done--whats-not)
- [Known limitations](#known-limitations)
- [Next steps](#next-steps)
- [How I used AI tools](#how-i-used-ai-tools)

## Quick start

Requirements: Docker with Compose v2 (for `make up`), `make` and Python 3.9+ (`python3`).
`make install`, `make test` and development mode also need [uv](https://docs.astral.sh/uv/) and
Node.js 22 (the version the Docker build uses).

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

## Services & URLs

| Service  | Address                    | What it is                                                                               |
| -------- | -------------------------- | ---------------------------------------------------------------------------------------- |
| Console  | http://localhost:5173      | nginx serving the React build and proxying `/v1`, `/admin` and `/healthz` to the backend |
| API      | http://localhost:8000      | The FastAPI gateway                                                                      |
| API docs | http://localhost:8000/docs | Interactive API docs (Swagger UI)                                                        |
| Postgres | localhost:5432             | Database                                                                                 |

nginx proxies the API so that the console and API share one origin (no CORS), with response
buffering off so that streamed (SSE) tokens reach the browser as they arrive.

Use `make logs` to follow backend and console logs, `make ps` to check container status,
`make db-shell` for a psql shell, and `make down` to stop.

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

## Demo: watch fallback happen

About two minutes. Break `fast-chat`'s deployments one by one with injected faults and watch the
gateway move down the chain: `fast-chat.gemma` → `fast-chat.qwen-flash` → `fast-chat.nemotron`.

You need the stack from the [Quick start](#quick-start) running (`make up`), with a real
`KODIKROUTER_API_KEY`: successful requests are real, billed calls (fractions of a cent). Run the
commands from inside the repo, in one bash or zsh terminal.

Faults live in the backend's memory, so keep only one backend on port 8000: don't leave
`make dev-backend` running next to the container.

### 1. Get the tokens

```bash
source scripts/dev-env.sh
```

This exports `ADMIN` (the `ADMIN_TOKEN` from `.env`) and `KEY` (a fresh gateway key named
`dev-shell`, created through `POST /admin/keys`).

Then define a helper that sends the same `fast-chat` request every time and prints only the
status line, the gateway headers and any error body:

```bash
ask() {
  curl -si http://localhost:8000/v1/chat/completions \
    -H "Authorization: Bearer $KEY" \
    -H "Content-Type: application/json" \
    -d '{"model": "fast-chat", "max_tokens": 30, "messages": [{"role": "user", "content": "Hello!"}]}' \
    | grep -iE '^(HTTP/|x-gateway-|\{"error")'
}
```

### 2. A normal request

```bash
ask
```

The primary deployment answers on the first try:

```text
HTTP/1.1 200 OK
x-gateway-deployment: fast-chat.gemma
x-gateway-attempts: 1
```

(HTTP header names are case-insensitive: these are `X-Gateway-Deployment` and
`X-Gateway-Attempts`. If a real upstream failure happens during the demo, you will see one more
attempt than shown here.)

### 3. Break the primary with a 503

```bash
curl -s -X PUT http://localhost:8000/admin/faults/fast-chat.gemma \
  -H "Authorization: Bearer $ADMIN" \
  -H "Content-Type: application/json" \
  -d '{"status_code": 503}'; echo
ask
```

503 is retryable, so the next deployment serves the request and the client still gets a 200:

```text
HTTP/1.1 200 OK
x-gateway-deployment: fast-chat.qwen-flash
x-gateway-attempts: 2
```

### 4. Make the fallback time out too

```bash
curl -s -X PUT http://localhost:8000/admin/faults/fast-chat.qwen-flash \
  -H "Authorization: Bearer $ADMIN" \
  -H "Content-Type: application/json" \
  -d '{"timeout": true}'; echo
ask
```

```text
HTTP/1.1 200 OK
x-gateway-deployment: fast-chat.nemotron
x-gateway-attempts: 3
```

An injected timeout fails at once, so you don't wait out `UPSTREAM_READ_TIMEOUT`.

### 5. A 400 is never retried

Replace the primary's fault with a 400:

```bash
curl -s -X PUT http://localhost:8000/admin/faults/fast-chat.gemma \
  -H "Authorization: Bearer $ADMIN" \
  -H "Content-Type: application/json" \
  -d '{"status_code": 400}'; echo
ask
```

A 400 means the request itself is bad, so there is no fallback. The client gets the error after
one attempt, and no `X-Gateway-Deployment` header because nothing served it:

```text
HTTP/1.1 400 Bad Request
x-gateway-attempts: 1
{"error":{"message":"injected: status 400","type":"invalid_request_error","param":null,"code":null}}
```

### 6. Cut a stream midway

Replace the primary's fault with a mid-stream one, then stream a reply long enough to be cut
(`-N` stops curl from buffering the events):

```bash
curl -s -X PUT http://localhost:8000/admin/faults/fast-chat.gemma \
  -H "Authorization: Bearer $ADMIN" \
  -H "Content-Type: application/json" \
  -d '{"status_code":503,"after_chunks":3}'; echo
curl -N http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer $KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "fast-chat", "stream": true, "max_tokens": 100,
       "messages": [{"role": "user", "content": "Count from 1 to 30."}]}'
```

The primary starts answering, then fails after three upstream chunks. You get the content sent so
far, one error event and `[DONE]` (content events shortened here):

```text
data: {..."model":"fast-chat","choices":[{"index":0,"delta":{"content":"..."},...}]}
...
data: {"error":{"message":"The upstream failed mid-stream: injected: mid-stream failure after 3 chunks","type":"server_error","param":null,"code":"upstream_stream_error"}}

data: [DONE]
```

The status was already 200, so there is no fallback, although a 503 before the first chunk would
have moved on. The upstream call is real, and no usage arrives before the cut, so the tokens and
cost are recorded as estimates.

### 7. Cancel a stream

Press Stop in the Playground during a long answer. The request shows Cancelled with ≈ estimated
tokens on the Usage page.

### 8. Remove all faults

```bash
curl -s -X DELETE http://localhost:8000/admin/faults -H "Authorization: Bearer $ADMIN"
curl -s http://localhost:8000/admin/faults -H "Authorization: Bearer $ADMIN"; echo
```

The delete prints nothing (204), and the list is now `{"data":[]}`.

### 9. See it in the console

Open http://localhost:5173 and log in with the admin token (`echo $ADMIN`).

- **Usage → Recent requests:** the five requests above are listed under the key `dev-shell`, with
  their **Served by**, **Status** and **Attempts**. Click a row to see each attempt's deployment,
  model ID, status and latency. Attempts that an injected fault failed carry an **Injected** badge.
  The cut stream shows **Interrupted**, and its token counts are marked **estimated**; its attempt
  has no badge, because it had started successfully.
- **Usage → Error rate per provider:** counts every upstream attempt, including fallback tries.
  Switch between **By vendor** and **By deployment**, and turn **Include injected faults** off to
  see real upstream failures only.
- **Playground:** to watch a fallback live, set the 503 fault from step 3 again, paste your key
  (`echo $KEY`), keep the model on `fast-chat` and send a message. The panel under the reply shows
  **Served by** `fast-chat.qwen-flash`, **2 attempts** and "fell back after 1 failure"; expand
  **Attempts** for the list. Then repeat step 8 to remove the fault.

## Architecture

```mermaid
flowchart TD
    subgraph Clients
        SDK[openai SDK]
        CURL[curl]
        UI[React console]
    end
    UI --> NGINX[nginx]

    subgraph App[FastAPI app]
        RID[Request-ID middleware] --> AUTH["Auth: API key or admin token"]
        AUTH --> V1["/v1 endpoints"]
        AUTH --> ADMIN["/admin endpoints"]
        V1 --> SVC[Services]
        SVC --> ROUTER["Router: catalog order, fault check, retry rules"]
        ROUTER --> IFACE[Provider interface]
        IFACE --> PROV["OpenAICompatibleProvider (httpx)"]
    end

    SDK --> RID
    CURL --> RID
    NGINX -->|/v1 and /admin| RID
    PROV --> KODIK[KodikRouter]

    CATALOG[("catalog.yaml")] -.->|read at startup| ROUTER
    AUTH -.->|key lookup| DB[("Postgres: api_keys, requests, request_attempts")]
    SVC -->|write usage| DB
    ADMIN -->|keys and usage queries| DB
```

### Lifecycle of a request

A non-streaming `POST /v1/chat/completions`:

1. The middleware assigns a request ID, returned as `X-Request-Id`.
2. The Bearer key is hashed (HMAC-SHA256 with `KEY_PEPPER`) and matched against active keys.
3. The body is validated. Only the supported fields are sent upstream (messages are passed
   through as sent).
4. The router looks up the alias in the catalog (unknown alias: 404 `model_not_found`).
5. For each deployment, in catalog order: apply any injected fault, then call the provider.
6. On a timeout, connection error, 429, 502, 503 or 504, try the next deployment. Any other
   error stops at once.
7. The request and one row per attempt are written in one commit, with `Decimal` cost from the
   serving deployment's prices. A failed write is logged and does not fail the request.
8. The reply is returned with `model` set back to the alias, plus `X-Gateway-Deployment` and
   `X-Gateway-Attempts`.

Requests rejected at step 2 or 3 are not recorded in usage.

### What changes for streaming

- **Peek before committing.** The router opens the upstream stream and reads the first chunk. A
  retryable failure up to that point falls back as above.
- **Headers come after.** `X-Gateway-Deployment` and `X-Gateway-Attempts` are sent once a
  deployment has produced that chunk.
- **No fallback after that.** If the stream breaks later, the client gets one error event, then
  `[DONE]`, and the request is recorded as `stream_interrupted`. The event is
  `{"error": {"message", "type", "param": null, "code"}}`, its message starts with
  `The upstream failed mid-stream: `, and `code` is `upstream_stream_error` (upstream sent an
  error), `upstream_stream_truncated` (the stream just stopped) or the code a failed request would
  get, such as `upstream_timeout`. The `openai` SDK raises it as `APIError`.
- **Usage is recorded in the generator's `finally`**, after the upstream is closed, so it also
  happens when the client disconnects, billed as described in decision 14. The gateway always asks upstream for usage, and passes it
  on only if the client set `stream_options.include_usage`.

### Project structure

```text
backend/app/
├── main.py        app factory and startup (config.py, middleware.py sit beside it)
├── api/           HTTP layer: auth dependencies, OpenAI-format errors
│   ├── v1/        chat completions and models
│   └── admin/     keys, catalog, faults, usage
├── services/      chat, streaming relay, API keys, fault config, seed
├── routing/       fallback router and fault injector
├── providers/     provider interface, OpenAI-compatible client, SSE parsing
├── catalog/       loads and validates catalog.yaml
├── billing/       Decimal cost calculation
├── usage/         records requests; usage queries
├── security/      key generation and hashing
├── schemas/       Pydantic request and response models
└── db/            SQLAlchemy models and sessions

frontend/src/
├── pages/
│   ├── keys/        create, list and revoke keys (_components/)
│   ├── playground/  send prompts (_components/, _hooks/)
│   ├── usage/       stats, chart, request log (_components/, _hooks/)
│   └── notFound/    404 page
├── ui/              components shared by pages (primitives/ is shadcn/ui)
├── api/             API client, queries, generated types
├── auth/            admin token gate and playground key
├── lib/             formatting, dates, SSE parsing, playground helpers
└── test/            MSW handlers and render helpers
```

### Data model

| Table              | One row per        | Key columns                                                                                                                         |
| ------------------ | ------------------ | ----------------------------------------------------------------------------------------------------------------------------------- |
| `api_keys`         | gateway key        | `name`, `key_prefix`, `key_hash` (unique), `last_used_at`, `revoked_at`                                                             |
| `requests`         | recorded request   | `id` (the request ID), `api_key_id`, `alias`, `final_deployment`, `status_code`, `input_tokens`, `output_tokens`, `cost`, `latency_ms`, `ttft_ms` |
| `request_attempts` | upstream attempt   | `request_id`, `attempt_no`, `deployment`, `model_id`, `status_code`, `error`, `latency_ms`                                          |

### Model catalog

The models clients can request live in `backend/catalog.yaml` (path set by `CATALOG_PATH`,
relative to `backend/`). It is loaded and validated at startup; if it is invalid, the app refuses
to start. Each key under `models` is a public alias that clients send as `model`:

```yaml
models:
  fast-chat:
    description: "Cheap and fast chat for everyday use"
    deployments:
      - name: fast-chat.gemma           # unique across the whole catalog
        provider: kodikrouter
        model_id: google/gemma-3-27b-it
        input_price_per_1m: "0.08"      # USD per 1M tokens, quoted
        output_price_per_1m: "0.45"
```

Deployment order is fallback order: the first deployment is primary, the rest are tried in turn.

| Alias           | Vendors, in fallback order       |
| --------------- | -------------------------------- |
| `smart-chat`    | Anthropic → OpenAI → Google      |
| `fast-chat`     | Google → Qwen → NVIDIA           |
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

### Database & migrations

Postgres schema is managed with Alembic (`backend/alembic/`). The database URL is read from
`DATABASE_URL` via the app settings, never from `alembic.ini`.

- The backend container runs `alembic upgrade head` on start (`backend/scripts/start.sh`), so
  `make up` always boots on the latest schema.
- `make migrate` applies migrations inside the running backend container.
- `make migration m="add foo"` autogenerates a new revision from the SQLAlchemy models (runs
  locally, so Postgres must be reachable at the `DATABASE_URL` in `.env`). Review it before
  committing.
- `make db-reset` stops the whole stack, deletes the database volume and starts only an empty
  `db`. Run `make up` afterwards.

## Key decisions & trade-offs

1. **Postgres, not SQLite.**
   - *Why:* `date_trunc` with time-zone conversion for daily buckets, exact `NUMERIC` for cost, and
     concurrent writes from parallel requests.
   - *Trade-off:* a database server is needed to run the app and the tests.

2. **API keys are `gw_` + `token_urlsafe(32)`, stored as HMAC-SHA256 with a server pepper, not
   bcrypt.**
   - *Why:* the keys are high-entropy, so a slow password hash adds little, and a deterministic
     digest allows one indexed lookup per request. The plain key is shown once. Unknown and
     revoked keys get the same 401.
   - *Trade-off:* changing `KEY_PEPPER` invalidates every key, and a lost key can't be recovered.

3. **Fallback lives in the gateway, with one retry rule.** KodikRouter's `models`, `route` and
   `kodikrouter/auto` are never used. Only timeouts, connection errors, 429, 502, 503 and 504
   move to the next deployment.
   - *Why:* the gateway controls the order and records every attempt. 500 is not in the brief's
     list. A locally invalid request (such as a bad header) or a missing upstream key would fail
     the same way everywhere. A malformed upstream reply is not retried either.
   - *Trade-off:* a 500 from one vendor reaches the client although another might have answered.
     Retried timeouts add latency, and the abandoned call may still be billed upstream.

4. **Upstream 401, 402 and 403 become 502** (`upstream_auth_error`, or
   `upstream_insufficient_credits` for 402).
   - *Why:* they concern the gateway's account, not the client's key. A 401 would make the
     `openai` SDK blame the client's key.
   - *Trade-off:* the SDK treats a 502 as transient and retries it, although a retry can't help.

5. **Streams commit to a deployment only after its first chunk.**
   - *Why:* until then nothing has reached the client, so fallback still works. An `{"error": ...}`
     first chunk follows the retry rule by its code (502 if it has none). An empty stream is a
     502 that is not retried.
   - *Trade-off:* response headers wait for the first chunk, and after it there is no transparent
     fallback.

6. **Usage is always requested upstream.** `include_usage` is forced on every stream.
   - *Why:* cost is computed from the raw upstream chunk, but usage is forwarded only if the client
     asked. KodikRouter can send usage on a chunk that also has choices. If the client asked for
     usage, it is sent as a separate chunk with empty `choices`, matching OpenAI's stream format;
     if not, usage is removed and the chunk's choices are kept.
   - *Trade-off:* a stream that ends before usage arrives has no upstream figures. An interrupted
     one, or one cut short by a client disconnect, is estimated (decision 14); a completed one is
     recorded with 0 tokens and 0 cost.

7. **Responses are rebuilt from an allowlist.** Upstream-only fields such as `provider`,
   `openrouter_metadata`, `native_finish_reason` and `usage.cost` are dropped, and `model` is set
   to the alias.
   - *Why:* the body doesn't expose the deployment (the `X-Gateway-Deployment` header does, on
     purpose), and the client never gets a float cost.
   - *Trade-off:* a new OpenAI field must be added to the list. `message` and `delta` are copied
     as they are, so upstream extras such as `reasoning` still pass through.

8. **Money is `Decimal` end to end.** Prices are quoted strings in `catalog.yaml` (unquoted
   numbers are rejected). The total is rounded once, `ROUND_HALF_UP`, to 8 places
   (`NUMERIC(18,8)`).
   - *Why:* no float rounding errors. The API returns cost as a string, and the console converts it
     to a number only for chart bar heights.
   - *Trade-off:* prices are a hand-copied snapshot, so costs are estimates.

9. **Recording is fail-open, and `X-Request-Id` is the usage row ID.**
   - *Why:* a failed usage write must not break a response. A stream is recorded in the
     generator's `finally`, with its own database session, shielded from cancellation.
   - *Trade-off:* a failed write loses that request's usage; it is only logged.

10. **Usage API definitions.** An error is status ≥ 400 or a mid-stream `error_type`. Days are
    bucketed in the caller's time zone (`tz`, default UTC). Error rates are per upstream attempt,
    grouped by vendor (the model ID prefix) or by deployment.
    - *Why:* per-attempt counting includes failures that fallback hid. KodikRouter is the only
      provider, so grouping by provider would give one row.
    - *Trade-off:* the provider error rate is not the share of requests that failed.

11. **Fault injection is a per-deployment check in the router** that raises a real
    `ProviderError`.
    - *Why:* retry rules, fallback, error mapping and recording behave as for real failures.
      Recorded errors carry an `injected:` marker so they can be filtered out.
    - *Trade-off:* faults live in one process's memory, and the HTTP client code is bypassed.

12. **The catalog is validated at startup.** Deployment names must be unique, and
    `kodikrouter/auto`, `~` moving aliases and `:batch` IDs are rejected. A test checks that each
    alias in the real catalog spans at least two vendors.
    - *Why:* a bad catalog should stop the app, not fail a request. `fast-chat` puts a
      direct-answer model first because reasoning models spent the token budget "thinking".
    - *Trade-off:* catalog changes need a restart, and the `fast-chat` primary is not its cheapest
      deployment.

13. **Console.** The admin token is kept in `localStorage` and the playground key in
    `sessionStorage`. API types are generated from the backend's OpenAPI schema. nginx serves the
    build and proxies `/v1`, `/admin` and `/healthz`, with buffering off for SSE. Routes are
    code-split.
    - *Why:* the admin token is entered once, a plain API key shouldn't outlive the tab, and one
      origin avoids CORS.
    - *Trade-off:* an XSS bug could read both stored secrets. Types must be regenerated by hand
      (`npm run gen:api`), and completion response types are hand-written.

14. **Mid-stream failures are reported to the client, not retried.** The client keeps the content
    sent so far, then gets one OpenAI-shaped error event, then `[DONE]`. The event's `code` is
    `upstream_stream_error` (the upstream sent an error), `upstream_timeout` (the read timed out)
    or `upstream_stream_truncated` (the stream stopped with neither `finish_reason` nor `[DONE]`);
    other transport failures use the code a failed request would get, such as
    `upstream_connection_error`. There is no fallback after the first chunk, and the `openai` SDK
    raises `APIError` on the event.
    - *Billing:* upstream usage if it arrived. Otherwise an estimate with tiktoken `o200k_base`,
      from the input messages and the text actually delivered, marked `usage_estimated`. The HTTP
      status stays 200, and the request is recorded as `stream_interrupted`.
    - *Why:* a second deployment can't continue another model's half-finished reply, and ending
      with a bare `[DONE]` would pass a cut reply off as a whole one.
    - *Trade-off:* the client has to handle an error after a 200, and an estimated cost can differ
      from what the upstream bills.
    - *Cancellation:* a client disconnect mid-stream closes the upstream request and bills partial
      usage: upstream usage if it arrived, otherwise an estimate of the prompt plus the text
      actually delivered (`usage_estimated`). No error event is sent, and the request is recorded
      as `cancelled` with no `error_type`, so cancelled requests are not counted as errors.

## Notable libraries

### Backend

| Library                          | Why                                                                  |
| -------------------------------- | -------------------------------------------------------------------- |
| FastAPI (on uvicorn)             | Async API with pydantic validation and a generated OpenAPI schema    |
| pydantic v2, pydantic-settings   | Request, response and catalog validation; typed settings from `.env` |
| httpx                            | Async upstream client with per-phase timeouts and streamed responses |
| SQLAlchemy 2.0 (async) + asyncpg | Typed models and queries without blocking the event loop             |
| Alembic                          | Versioned schema migrations                                          |
| PyYAML                           | Loads the model catalog                                              |
| tiktoken                         | Local token estimates when the upstream sends no usage               |
| uv                               | Locked, reproducible Python environment, locally and in Docker       |
| pytest, pytest-asyncio           | Test runner with async tests                                         |
| respx                            | Mocks upstream httpx calls, so tests never reach the real API        |
| openai (tests only)              | Acceptance tests with the official SDK                               |

### Frontend

| Library                          | Why                                                   |
| -------------------------------- | ----------------------------------------------------- |
| React, TypeScript, Vite          | Typed UI with a fast dev server and build             |
| TanStack Query                   | Fetching, caching and polling of server data          |
| React Router                     | Client-side routes, and filters kept in the URL       |
| shadcn/ui (Radix) + Tailwind CSS | Accessible components whose source lives in the repo  |
| Recharts                         | Daily usage chart                                     |
| openapi-typescript               | API types generated from the backend's OpenAPI schema |
| Vitest, Testing Library, MSW     | Screen tests against a mocked HTTP API                |

### Infrastructure

| Library              | Why                                                            |
| -------------------- | -------------------------------------------------------------- |
| Docker Compose       | Starts Postgres, backend and console with one command          |
| nginx (unprivileged) | Serves the console and proxies the API without running as root |

## Testing

```bash
make setup
make install
make test
```

`make test` runs the backend tests (pytest), then the console tests (Vitest). The first two
commands are needed once. Postgres starts automatically (only the `db` container); backend tests
use a separate `gateway_test` database. Tests never call the real API: respx mocks the upstream.

| Suite    | Tests                 |
| -------- | --------------------- |
| Backend  | 561                   |
| Frontend | 344, in 27 test files |

Covered:

- `Decimal` cost calculation
- the fallback matrix (which errors are retried), for normal and streaming requests
- usage recording, including streamed requests
- API key and admin auth
- the OpenAI error format
- acceptance tests with the official `openai` SDK
- the usage API
- the console screens, with MSW

`make lint` runs ruff, mypy and ESLint.

CI (GitHub Actions) runs backend lint, type-check and tests against a Postgres service, frontend lint, tests and build, and builds both Docker images on every push and pull request.

### Live checks

These make real, billed calls, so they are not part of `make test`. With the gateway running:

```bash
make sdk-smoke KEY=<gateway key>
```

It checks the model list, a chat, a streamed chat and an unknown model with the `openai` SDK
(see [Live SDK check](#live-sdk-check)). The [fallback demo](#demo-watch-fallback-happen) is a
manual live check.

## API reference

Both kinds of auth use `Authorization: Bearer <token>`: **API key** is a gateway key, **Admin** is
`ADMIN_TOKEN`.

| Method | Path                           | Auth    | Purpose                                                     |
| ------ | ------------------------------ | ------- | ----------------------------------------------------------- |
| POST   | `/v1/chat/completions`         | API key | Chat completion, optionally streamed, with fallback         |
| GET    | `/v1/models`                   | API key | List the model aliases                                      |
| GET    | `/v1/models/{model}`           | API key | Get one alias                                               |
| GET    | `/admin/keys`                  | Admin   | List API keys                                               |
| POST   | `/admin/keys`                  | Admin   | Create a key; the plain key is returned once                |
| DELETE | `/admin/keys/{key_id}`         | Admin   | Revoke a key                                                |
| GET    | `/admin/catalog`               | Admin   | Aliases with their deployments and prices                   |
| GET    | `/admin/usage`                 | Admin   | Totals and a series by `day`, `model` or `key` (`group_by`) |
| GET    | `/admin/usage/providers`       | Admin   | Error rate and latency per vendor and deployment            |
| GET    | `/admin/requests`              | Admin   | Paged request log                                           |
| GET    | `/admin/requests/{request_id}` | Admin   | One request with its attempts                               |
| GET    | `/admin/faults`                | Admin   | List active faults                                          |
| PUT    | `/admin/faults/{deployment}`   | Admin   | Set a fault on a deployment                                 |
| DELETE | `/admin/faults/{deployment}`   | Admin   | Remove one fault                                            |
| DELETE | `/admin/faults`                | Admin   | Remove all faults                                           |
| GET    | `/healthz`                     | None    | Liveness check                                              |

The usage and request log endpoints accept `from`, `to`, `tz`, `api_key_id` and `model` filters.
Full request and response schemas are at http://localhost:8000/docs.

A fault body takes `status_code` (400-599) or `"timeout": true`, plus optional `delay_ms`, `times`
and `after_chunks`. The `FAULTS` setting takes the same fields.

**Mid-stream faults (`after_chunks`, 1 or more).** A streaming request calls the real upstream
(so it is billed), receives that many upstream chunks, then fails as if the upstream had sent an
error with `status_code`, or as if the read had timed out. For example:
`{"status_code": 503, "after_chunks": 3}`.

- Output has already started, so there is no retry or fallback, whatever the code. The stream ends
  with an error event and `[DONE]`, and the request is recorded as 200 with `error_type`
  `stream_interrupted`.
- **Non-streaming requests ignore these faults,** and they do not count against `times`.
- A streaming request uses up one of `times` even if the upstream ends before N chunks (the fault
  then never fires) or fails on its own first.
- The attempt itself is recorded as successful, so the console shows no **Injected** badge and the
  provider error rate does not count it, as with a real mid-stream failure.

## What's done / what's not

### Core requirements

Backend:

- [x] Python 3.11+ and FastAPI
- [x] `POST /v1/chat/completions` works with the official `openai` SDK
- [x] Request fields `model`, `messages`, `temperature`, `max_tokens`, `stream`, `stream_options`
- [x] SSE streaming
- [x] Model aliases from a YAML catalog, listed at `GET /v1/models`
- [x] KodikRouter upstream with async httpx, behind a provider interface
- [x] Gateway-side fallback with the retry rules, and `X-Gateway-Deployment`
- [x] API keys: hashed, shown once, Bearer auth; admin create, list and revoke
- [ ] Usage and `Decimal` cost per request and attempt, with a usage API (partial: requests rejected by authentication or body validation are not recorded, and a failed database write loses the record)
- [x] Errors in the OpenAI format
- [x] Fault injection
- [x] Postgres with Alembic migrations
- [x] pytest and respx tests that never call the real API

Console:

- [x] Admin token login
- [x] API keys: create, list, revoke
- [x] Playground, streaming and non-streaming
- [x] Usage: totals, daily chart, request log with attempts, error rate per provider

Deliverables:

- [x] `docker compose` setup, `.env.example`, `Makefile` and seed script
- [x] Backend and console tests
- [x] README with quick start and design notes
- [x] README section "How I used AI tools"

### Optional extras

| Extra                  | Status   | What is in the code                                                                 |
| ---------------------- | -------- | ----------------------------------------------------------------------------------- |
| Cancellation           | ✅ Done  | Stop button, upstream cancelled on disconnect, partial usage recorded               |
| Mid-stream failure     | ✅ Done  | Error event, then `[DONE]`; recorded as `stream_interrupted`, with estimated tokens if no usage arrived |
| Price sync             | Not done | Prices are copied by hand                                                           |
| Circuit breaker        | Not done |                                                                                     |
| Rate limits & budgets  | Not done |                                                                                     |
| Routing strategies     | Not done | Catalog order only                                                                  |
| Caching                | Not done |                                                                                     |
| Token estimation       | Partial  | Used for interrupted and cancelled streams; not yet for completed streams without usage |
| Tool calling           | Not done | `tools` and `tool_choice` are dropped                                               |
| Second provider        | Not done | The provider interface and registry are ready; only KodikRouter is registered       |
| Operations             | Partial  | CI and request IDs on all responses done; no JSON logs, Prometheus or load test     |

## Known limitations

- **Fault injection is in memory, per process.** Several workers would each have their own faults.
- **No total deadline per request.** `UPSTREAM_READ_TIMEOUT` limits the wait between bytes, per
  attempt. Silent upstreams can cost about the number of deployments × that timeout (3 × 60 s), and
  an upstream that keeps trickling bytes has no limit.
- **A client disconnect only partly stops the work.**
  - A disconnect before the first chunk is only noticed once that chunk arrives.
  - A non-streaming request runs to completion when the client disconnects and is billed in full.
  - Whether KodikRouter stops generating or billing when the connection closes is not verified.
- **Mid-stream error events pass on the upstream's own message,** with the deployment's model ID
  replaced by the alias. Unlike errors before the stream, it is not swapped for a fixed message.
- **Token estimates are approximate.** The upstream models use their own tokenizers, not
  `o200k_base`. Images, audio, reasoning and tool calls are not counted. If the encoding can't be
  loaded, a rough four characters per token is used.
- **Estimates cover interrupted and cancelled streams only.** A completed stream without usage
  still records 0 tokens.
- **Prices are estimates,** copied by hand from KodikRouter's catalog.
- **SDK retries stack on gateway fallback.** The `openai` SDK retries 429 and 5xx responses by
  default (`max_retries=2`), and each retry runs the gateway's whole fallback chain again. With
  three deployments, one call can become up to nine upstream attempts, recorded as three
  requests. Pass `max_retries=0` to the client to leave retrying to the gateway.
- **One shared admin token, no roles,** and the console keeps it in `localStorage`.
- **Requests rejected by validation are not recorded** (invalid body, such as empty `messages`), even with a valid key, because FastAPI validates the body before the handler runs. Next step: validate inside the handler, after authentication, and record a 400.
- **Unauthenticated requests are not recorded,** as there is no key to attribute them to. They are visible only in the application logs (uvicorn's access log).
- **The 2 MB body limit is enforced by nginx only,** so direct calls to the backend (port 8000) are not limited. On a 413 the `X-Request-Id` is nginx's own `$request_id` (32 hex characters), not a UUID, because the backend never sees the request; it is not in the usage log.
- **Recording is fail-open.** If the database write fails, the response still succeeds and the record is lost (logged at ERROR with the request ID).
- **The provider error rate groups by vendor prefix,** because there is a single upstream provider.

## Next steps

In priority order:

1. Estimate tokens for completed streams without usage, and cancel non-streaming upstream calls
   when the client leaves.
2. Add a total deadline per request.
3. Sync prices from KodikRouter's catalog.
4. Add a circuit breaker with a deployment health view.
5. Add per-key rate limits and budgets, enforced atomically.
6. Move fault and breaker state to Redis, so that workers share it.
7. Add structured logs, metrics and CI.

## How I used AI tools

I worked with Claude throughout the project, but I made the decisions and checked
the results myself.

**Planning.** I gave Claude the task PDF and asked it to analyse the brief: the
requirements, the ambiguous points and the risks. I added my own requirements and
preferences, then asked for a step-by-step roadmap where every feature is one commit.
After reviewing and adjusting the plan, I asked for detailed instructions for each
commit, including small, focused prompts for Claude Code rather than one prompt per
large feature.

**Guardrails.** I created a `CLAUDE.md` with the brief's hard requirements (retry
rules, Decimal money, OpenAI error format, no real API calls in tests) and my
architecture rules (for example the frontend structure: shared components in
`src/ui/`, page components in `src/pages/<page>/_components/`), and later enforced
part of it with an ESLint rule. Claude Code reads this file in every session, so the
rules held across the whole project.

**Review and verification.** I reviewed every diff before committing and ran the
tests and lint each time. I also ran report-only audit prompts in the middle of the
project (security, requirements compliance, live behaviour) and fixed the findings in
separate `fix:` commits. A few examples of problems caught this way:
- an audit found that a missing upstream key produced an invalid HTTP header, which
  was classified as a retryable connection error, so the gateway retried every
  deployment; it is now a non-retryable error
- a live smoke test against KodikRouter showed that responses carried upstream-only
  fields (`provider`, `openrouter_metadata`, a float `usage.cost`) and that usage
  arrives on a chunk that also has `choices`; this led to the response sanitizer and
  to reading usage from the raw chunk
- I cross-checked the gateway's Decimal cost against KodikRouter's own `usage.cost`,
  and they matched exactly
- when I reordered the catalog, a block ended up under the wrong alias; the catalog
  validation test caught it before it was committed
- testing real models showed that some "fast" models spend their token budget on
  reasoning, so I put a direct-answer model first in `fast-chat`

AI made me much faster, especially on Python and FastAPI, which are not my main
stack, but it was not always right: some suggestions had to be corrected after real
testing. Verifying everything with tests, audits and live traffic was the most
important part of the workflow.