# feat(routing): add deployment fallback

## Commit message

```
feat(routing): add deployment fallback

- Router tries an alias's deployments in catalog order
- falls back only on retryable errors (timeout, connection, 429, 502, 503, 504);
  stops immediately on non-retryable ones (400, 401, 402, 403, 404, 500)
- every attempt recorded with status, error kind and latency
- all deployments failed → last error returned in OpenAI format
- X-Gateway-Deployment and X-Gateway-Attempts headers; fallback logged per request id
- fallback implemented in the gateway (no KodikRouter models/route/auto)
```

## Summary

This commit replaces "call the first deployment" with gateway-side fallback. A new `Router`
tries an alias's deployments in catalog order. When an upstream call fails with a retryable
error, it moves on to the next deployment. When a call fails with a non-retryable error, it stops
and returns that error. Fallback lives entirely in the gateway. KodikRouter's `models`, `route`
and `kodikrouter/auto` are never used.

There are four parts:

- **Routing types.** `Attempt`, `RouteResult`, `RoutingFailed`, and a small latency helper.
- **Router.** The fallback loop. It decides whether to retry only from `err.retryable`.
- **Wiring.** The router is built at startup and the chat service calls it. The endpoint returns
  `X-Gateway-Deployment` and `X-Gateway-Attempts`.
- **Smoke tests.** Two respx tests: one where a retryable error falls back, and one where a
  non-retryable error stops routing. The full matrix comes in the next commit.

Checks run before committing:

- `uv run pytest`: 187 passed. That is the 185 existing tests plus 2 routing smoke tests.
- `uv run ruff check .` and `ruff format --check .`: clean.
- `uv run mypy app`: strict, clean (41 source files).
- `uv run mypy --strict tests`: clean (20 source files).

## Structure

```
llm-gateway/
└── backend/
    ├── app/
    │   ├── main.py                    # builds Router in lifespan; exposes X-Gateway-Attempts via CORS
    │   ├── api/
    │   │   ├── deps.py                # get_router(request)
    │   │   └── v1/
    │   │       └── chat.py            # sets X-Gateway-Deployment and X-Gateway-Attempts
    │   ├── routing/
    │   │   ├── __init__.py            # new: re-exports
    │   │   ├── types.py               # new: Attempt, RouteResult, RoutingFailed, latency helper
    │   │   └── router.py              # new: Router
    │   └── services/
    │       └── chat.py                # complete_chat now goes through the Router
    └── tests/
        ├── conftest.py                # app fixture also sets app.state.router
        └── test_routing_smoke.py      # new: 2 tests (respx, never the real API)
```

## Changes by area

### Routing types (`app/routing/types.py`)

| Type | Fields / behaviour |
| ---- | ------------------ |
| `Attempt` (frozen dataclass) | `attempt_no` (1-based), `deployment`, `provider`, `model_id`, `ok`, `status_code`, `error_kind`, `error_message`, `latency_ms` |
| `RouteResult` (frozen dataclass) | `response` (upstream JSON), `deployment` (the one that served the request), `attempts` |
| `RoutingFailed(Exception)` | `error` (the `ProviderError` to report to the client), `attempts`; its message is `str(error)` |
| `start_timer()` / `elapsed_ms(started)` | `time.perf_counter()` based; returns whole milliseconds via `round` |

The dataclasses use `slots=True`. `RoutingFailed` is a plain exception class because frozen
dataclasses don't combine cleanly with `Exception`.

### Router (`app/routing/router.py`)

`Router(catalog, providers)` has two methods:

- **`_candidates(alias)`** returns the alias's deployments in catalog order. A one-line comment
  marks it as the single place to filter them later, for example for a circuit breaker.
- **`chat(alias, payload, request_id)`** runs this loop:
  1. `catalog.get(alias)`. An unknown alias raises `model_not_found` (404) before any attempt.
  2. Strips `models` and `route` from the payload once, before the loop.
  3. For each candidate, it calls `providers.get(d.provider).chat(d.model_id, payload)`, times
     the call, and records an `Attempt`.
  4. **Success:** returns `RouteResult`.
  5. **`ProviderError`:** records a failed `Attempt`.
     - Not retryable: raises `RoutingFailed(err, attempts)` immediately.
     - Retryable: logs a WARNING with `request_id`, deployment, `status_code` and `kind`, then
       tries the next candidate.
  6. **Every candidate failed:** raises `RoutingFailed(last_error, attempts)`.

Only `err.retryable` drives the retry decision. The status list stays in `is_retryable` in
`app/providers/base.py`, so this file has no status-code checks.

### Wiring

- **`app/main.py`:** `lifespan` builds `Router(catalog, registry)` and stores it on
  `app.state.router`. `X-Gateway-Attempts` is added to the CORS `expose_headers`, so browser
  clients can read it.
- **`app/api/deps.py`:** `get_router(request) -> Router`, the same pattern as `get_catalog` and
  `get_providers`.
- **`app/services/chat.py`:** the new signature is
  `complete_chat(request, router, request_id) -> (body, deployment, attempts)`.
  - It calls `router.chat(request.model, request.to_upstream_payload(), request_id)`.
  - It validates the body as before. A malformed body is still a 502 `upstream_error`.
  - It rewrites `"model"` to the alias.
  - On `RoutingFailed`, it raises `gateway_error_from_provider(exc.error)` with
    `X-Gateway-Attempts` added to the error's headers.
  - The malformed-response 502 also carries `X-Gateway-Attempts`.
- **`app/api/v1/chat.py`:** gets the router and the request ID as dependencies. On success it
  returns `X-Gateway-Deployment: <deployment.name>` and `X-Gateway-Attempts: <count>`.

`GatewayError` already had an optional `headers` field that the exception handler sends, so error
responses needed no handler changes.

### Tests

`tests/test_routing_smoke.py` (2 tests). The fixture catalog alias `test-chat` maps to
`vendor-a/model-1` → `vendor-b/model-2` → `vendor-c/model-3`. Each upstream model has its own
respx route, matched on the request body's `"model"` field (`json__model=...`). That way each
test can check which deployments were actually called.

| Scenario | What is checked |
| -------- | --------------- |
| Primary 503, secondary 200 | 200, `X-Gateway-Deployment: test-chat.secondary`, `X-Gateway-Attempts: 2`, primary and secondary each called once, tertiary never called |
| Primary 400 | 400 in OpenAI error format, `X-Gateway-Attempts: 1`, secondary and tertiary never called |

`tests/conftest.py`: ASGITransport doesn't run the lifespan, so the `app` fixture now also sets
`app.state.router`. No existing test assertions changed. The existing upstream 429, 503, timeout
and connection-error tests now go through all three `test-chat` deployments before returning the
error. They still pass because every call fails the same way.

## Decisions and reasoning

1. **One source of truth for retryability.** The router only reads `err.retryable`. The status
   list (429, 502, 503, 504 plus timeout and connection) is defined once, in `is_retryable`.
   Fallback and the future streaming path can't disagree about what is retryable.
2. **Non-retryable errors stop immediately.** A 400, 401, 402, 403 or 404 describes the request
   or the gateway's credentials. Another deployment would fail the same way, and it would cost
   another upstream call. 500 is also not retried, because the brief doesn't list it as
   retryable.
3. **The last error is returned when every deployment fails.** It is the most recent signal
   about upstream health, and it goes through the same `gateway_error_from_provider` mapping as
   before. The client error format doesn't change.
4. **Every attempt is recorded.** Each `Attempt` has the status, error kind, message and latency.
   The usage commit can store them per request without changing the router.
5. **`X-Gateway-Attempts` on errors too.** When a request fails after fallback, the number of
   tries helps clients and operators debug it. It reuses the existing `GatewayError.headers`.
6. **`_candidates` as the single filter point.** A circuit breaker or health-based skipping can
   be added there later without touching the loop.
7. **`models` and `route` are stripped in the router too.** The request allow-list and the
   provider already exclude them. Stripping them in the router as well means fallback never
   depends on another layer to keep upstream routing out. `kodikrouter/auto` is rejected as a
   `model_id` when the catalog loads.

## Open points / follow-ups

- **The fallback log on the last deployment.** The WARNING says "trying next deployment" even
  when the failing deployment was the last one. Only the message is wrong; behaviour is correct.
- **An empty candidate list.** The catalog guarantees at least one deployment per alias, and the
  router asserts that `last_error` is set after the loop. If `_candidates` later filters out
  every deployment (for example with a circuit breaker), that assert fails instead of returning
  a clean error.
- **No `X-Gateway-Attempts` on an unknown model.** `model_not_found` is raised before any
  attempt, so that 404 has no attempts header.
- **A malformed 200 doesn't fall back.** A body that fails `ChatCompletionResponse` validation
  returns a 502 right away. It doesn't try the next deployment.

## Next steps

- Full routing test matrix: every retryable and non-retryable status, timeouts, connection
  errors, all deployments failing, and attempt contents.
- Streaming with fallback, retrying only before the first chunk reaches the client.
- Record usage per request, including the attempts and the serving deployment.
