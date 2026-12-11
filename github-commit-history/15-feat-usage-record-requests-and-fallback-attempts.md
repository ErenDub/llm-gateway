# feat(usage): record requests and fallback attempts

## Commit message

```
feat(usage): record requests and fallback attempts

- one requests row per authenticated chat request (success, routing failure,
  unknown alias, malformed upstream) with key, alias, final deployment,
  tokens from upstream usage, Decimal cost, latency, status and error
- one request_attempts row per deployment tried, now with provider and model_id
- cost priced by the deployment that served the request; failed attempts cost 0
- request id equals the X-Request-Id returned to the client
- fail-open: a recording failure is logged and never breaks the response
```

## Summary

Every authenticated non-streaming chat request now leaves a record in the database: one row in
`requests` for the client-facing outcome, and one row in `request_attempts` for each deployment
that was tried. This is the data the usage console and the per-deployment error rates will read.

There are four parts:

- **Schema.** `request_attempts` gains `provider` and `model_id`, plus an index on
  `(deployment, created_at)`. The Alembic migration is included.
- **Recorder.** A new `app/usage/` package builds the rows, prices the request with `Decimal`,
  and writes everything in one commit. It does not import FastAPI.
- **Chat service.** `complete_chat` times the request and records every outcome: success,
  routing failure, unknown alias and malformed upstream body.
- **Tests.** 10 end-to-end tests read the rows back from the database after real requests.

Checks run before committing:

- `uv run pytest`: 245 passed. That is the 235 existing tests plus 10 new ones.
- `uv run ruff check .` and `ruff format --check .`: clean.
- `uv run mypy app`: strict, clean (43 source files).
- `uv run mypy --strict tests`: clean (29 source files).

## Structure

```
llm-gateway/
└── backend/
    ├── alembic/versions/
    │   └── 32da23fd8048_add_provider_and_model_id_to_request_.py   # new: columns + index
    ├── app/
    │   ├── api/v1/chat.py         # changed: injects session and authenticated key
    │   ├── db/models.py           # changed: RequestAttempt.provider, model_id, new index
    │   ├── services/chat.py       # changed: times and records every outcome
    │   └── usage/
    │       ├── __init__.py        # new: public exports
    │       └── recorder.py        # new: UsageRecord, usage_from_response, record_usage,
    │                              #      safe_record_usage
    └── tests/
        └── test_usage_recording.py   # new: 10 end-to-end recording tests
```

## Changes by area

### Schema (`app/db/models.py` + migration)

- **`RequestAttempt.provider`**: `String(100)`, NOT NULL.
- **`RequestAttempt.model_id`**: `String(200)`, NOT NULL. This is the upstream model ID, which
  is never shown to clients but is needed to debug a specific deployment.
- **`ix_request_attempts_deployment_created_at`** on `(deployment, created_at)`. It serves
  "error rate of deployment X over the last N minutes" queries.
- **Migration `32da23fd8048`.** Adds both columns and the index. The downgrade drops them in
  reverse order.

### Recorder (`app/usage/recorder.py`)

**`UsageRecord`** is a frozen, slotted dataclass. It holds everything needed for one request:
request ID, API key ID, alias, stream flag, status code, final deployment (or `None`), error type
and message, input and output tokens, latency, optional TTFT, and the tuple of attempts.
`ttft_ms` is the last field because it is the only one with a default.

**`usage_from_response(body) -> (input, output)`**

- Reads `usage.prompt_tokens` and `usage.completion_tokens`.
- Returns `(0, 0)` if `usage` is missing or not an object, or if either field is missing,
  negative, a bool, or not an int. Negatives are rejected here because the cost calculation
  raises on them.

**`record_usage(session, record)`**

- **Cost.** `cost_for_deployment(final_deployment, input, output)`, or `Decimal("0")` when no
  deployment served the request.
- **Request row.** The request ID is the primary key. `final_deployment` and `provider` come
  from the serving deployment. `alias` is cut to 200 characters (the column length) and
  `error_message` to 1000.
- **Attempt rows.** One per attempt, with `attempt_no`, `deployment`, `provider`, `model_id`,
  `status_code` and `latency_ms`. `error` is `"<kind>: <message>"`, cut to 1000 characters, or
  `None` for a successful attempt.
- **One commit** for the request and all its attempts.

**`safe_record_usage(session, record)`**

- Calls `record_usage`. On any exception it logs at ERROR with the request ID and traceback,
  rolls back, and returns normally.
- If the rollback itself fails (for example, on a dropped connection), that is logged too, so
  the function never raises.

### Chat service (`app/services/chat.py`)

- **Signature.** `complete_chat(request, router, session, api_key, request_id)`.
- **Timing.** A `time.perf_counter()` mark (via `start_timer()`) is taken at the top of
  `complete_chat`. Every record's `latency_ms` is measured from it.
- **`_UsageContext`.** A small frozen dataclass that holds the per-request data and provides
  `record_success` and `record_error`, so each branch stays short.

| Outcome | Recorded status | `error_type` | Final deployment | Attempts | Tokens / cost |
| ------- | --------------- | ------------ | ---------------- | -------- | ------------- |
| Success | 200 | — | Serving deployment | All | From `usage`, priced by the serving deployment |
| `RoutingFailed` | Client-facing status (e.g. 400, 502, 504) | `GatewayError.code`, or `.type` if there's no code | `None` | All | 0 / 0 |
| Unknown alias | 404 | `model_not_found` | `None` | None | 0 / 0 |
| Malformed upstream body | 502 | `upstream_error` | `None` | All | 0 / 0 |

On routing failures the stored `error_message` is the client-facing one, so the upstream model
ID has already been replaced with the alias.

### Endpoint (`app/api/v1/chat.py`)

- Adds `SessionDep` and `ApiKeyDep` and passes them into `complete_chat`. The endpoint only
  passes them through.
- FastAPI caches dependencies per request, so `require_api_key` still runs once, and the
  recorder uses the same session that authenticated the key.

### Tests (`tests/test_usage_recording.py`)

Each test sends a real request through the app, with the upstream mocked per model by
`mock_chat_upstream`. It then reads `requests` and `request_attempts` through `db_session`.

| Scenario | What's checked |
| -------- | -------------- |
| Success on primary (1000 / 500) | One row whose ID matches `X-Request-Id`; API key, alias, `stream=False`, 200, `test-chat.primary`, `kodikrouter`, tokens, cost exactly `Decimal("0.00200000")`, `latency_ms` an int ≥ 0. One successful attempt with provider and `model_id` |
| 503 → 200 on secondary | Final deployment `test-chat.secondary`, cost `Decimal("0.00125000")` at the secondary's prices. Attempt 1: status 503 with an error text; attempt 2 succeeded |
| Upstream 400 | Status 400, error type and message set, no final deployment, cost 0, 1 attempt |
| Upstream 401 | Request status 502, `upstream_auth_error`; the attempt keeps status 401 |
| 503 → 502 → 504 | Status 504, 3 attempts in order |
| Alias `"nope"` | Status 404, alias `"nope"`, `model_not_found`, no upstream call, no attempts |
| No `usage` in the body | Status 200, tokens 0 / 0, cost 0 |
| Empty `messages`; missing key | No rows in either table |
| `record_usage` raises | Client still gets 200 with `X-Gateway-Deployment`; no rows; an ERROR log containing the request ID |

The `request_attempts` table has no `ok` column. A successful attempt is checked as
`status_code is None` and `error is None`, which matches how the router builds it.

## Decisions and reasoning

1. **Fail-open recording.** By the time usage is written, the client has already been served or
   has its error. A database outage must not turn a good completion into a 500. The cost is that
   a failed write loses that request's usage and cost from accounting. The ERROR log includes the
   request ID so the loss can be found and reconciled.
2. **The request ID is the primary key.** It is the same UUID returned in `X-Request-Id`, so a
   client's bug report leads straight to the row. `RequestIdMiddleware` always generates it on
   the server, so clients can't collide with or overwrite rows.
3. **Price by the serving deployment only.** Failed attempts produced no tokens, so they cost
   nothing. A fallback request is priced at the deployment that actually answered, not at the
   primary.
4. **Record the client-facing error, not the upstream one.** `requests` stores what the client
   saw (e.g. 502 `upstream_auth_error`). `request_attempts` stores what each upstream returned
   (e.g. 401). Each table answers a different question: what clients experience, and how each
   deployment behaves.
5. **One commit per request.** A request row never exists without its attempts, and the reverse.
6. **No FastAPI in `app/usage/`.** The recorder takes a plain `AsyncSession` and a dataclass,
   so the streaming path and any background job can reuse it.

## Open points / follow-ups

- **Malformed upstream bodies don't count against the deployment.** The serving attempt is
  stored as successful, even though the client got a 502. Error rates computed from
  `request_attempts` will miss these.
- **Provider column lengths differ.** `requests.provider` is `String(50)` but
  `request_attempts.provider` is `String(100)`. Neither is truncated, since provider names come
  from the catalog config.
- **Not recorded yet.** Unexpected exceptions (500s) and the temporary streaming 400 guard don't
  write a row.
- **`usage_estimated` and `cancelled`** on `requests` are always left at their defaults until
  streaming lands.
- **Layering.** `services/chat.py` imports `AuthenticatedKey` from `app.api.deps`. It already
  depended on `app.api.errors`, so this isn't new, but passing the key ID would remove it.

## Next steps

- Streaming with fallback, recording TTFT, estimated usage when the stream has none, and
  cancelled requests through the same recorder.
- Usage and per-deployment error-rate endpoints for the admin console, using the new index.
