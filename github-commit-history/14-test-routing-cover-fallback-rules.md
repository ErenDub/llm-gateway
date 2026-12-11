# test(routing): cover fallback rules

## Commit message

```
test(routing): cover fallback rules

- router unit tests with a scripted fake provider: every retryable status,
  timeouts and connection errors fall back; 400/401/402/403/404/500 stop
- mixed sequences (503→400 stops, 503→502→504 returns the last error)
- end-to-end tests check status, OpenAI error shape, X-Gateway-* headers
  and that later deployments are never called after a stop or a success
- upstream bodies never contain models/route/kodikrouter/auto
- reusable FakeProvider and respx upstream helpers for later tests
```

## Summary

This commit adds the full routing test matrix that the previous commit promised. It contains
only tests. No application code changed.

There are three parts:

- **Reusable helpers.** `FakeProvider`, a scripted in-memory `Provider`, and
  `mock_chat_upstream`, a single respx route that returns a scripted outcome for each upstream
  model. The streaming tests will reuse both.
- **Router unit tests.** The `Router` runs directly against `FakeProvider`, with no HTTP and no
  app. Each test checks every field of every attempt and the fallback WARNING logs.
- **End-to-end tests.** Requests go through `POST /v1/chat/completions` with a real API key and
  the mocked upstream. Each test checks the HTTP status, the error shape, the `X-Gateway-*`
  headers, the per-model call counts, and what was sent upstream.

Checks run before committing:

- `uv run pytest`: 235 passed. That is the 201 existing tests plus 34 new ones: 5 helper
  self-tests, 18 router tests and 11 end-to-end tests.
- `uv run ruff check .` and `ruff format --check .`: clean.
- `uv run mypy app`: strict, clean (41 source files).
- `uv run mypy --strict tests`: clean (28 source files).
- Coverage, measured once with `uv run --with pytest-cov`. `pytest-cov` was not added as a
  dependency. `app/routing/` and `app/providers/base.py` have 100% line and branch coverage.

## Structure

```
llm-gateway/
└── backend/
    └── tests/
        ├── fakes.py                   # new: FakeProvider
        ├── upstream.py                # new: mock_chat_upstream, UpstreamMock, ok_response
        ├── test_fakes.py              # new: 3 self-tests for FakeProvider
        ├── test_upstream_helper.py    # new: 2 self-tests for the upstream helper
        ├── test_router.py             # new: 18 Router unit tests (matrix rows 1–16, 19, 20)
        └── test_fallback_e2e.py       # new: 11 end-to-end tests (rows 2, 6–8, 10, 14–18, 20)
```

## Changes by area

### Test helpers

**`tests/fakes.py`: `FakeProvider`**

- **Script.** It is built from `dict[model_id, list[response dict | ProviderError]]`. Each
  `chat()` call takes the next outcome for its model. It returns a response dict or raises a
  `ProviderError`.
- **Call log.** Every call is saved in `calls` as `(model_id, payload)`. The payload is a deep
  copy, so later changes to it can't affect the log. `calls_for(model_id)` returns the count for
  one model.
- **Unexpected calls.** Calling a model with no outcomes left fails the test with `pytest.fail`.
- **Unscripted methods.** `stream()` raises `NotImplementedError` for now. `aclose()` does
  nothing.

**`tests/upstream.py`: `mock_chat_upstream(respx_mock, outcomes)`**

- **Route.** It registers one respx route on
  `POST https://upstream.test/v1/chat/completions`. The route's `side_effect` reads `"model"`
  from the request body and returns or raises that model's outcome.
- **Outcomes.** An outcome is either an `httpx.Response` or an `httpx.RequestError`, given as an
  instance or a class. A class is created with the real request attached. The tests use
  `ReadTimeout`, `ConnectError` and `LocalProtocolError`.
- **Repeat or sequence.** A single outcome is served on every call to that model. A list is used
  up in order, so a retry test can script failure-then-success on one model.
- **Fresh responses.** Each call gets a new copy of the scripted `httpx.Response`, so the same
  outcome can be served more than once.
- **Recording.** The returned `UpstreamMock` provides `calls_for(model_id)`,
  `payloads_for(model_id)` and `payloads`, which is every body sent, in order.
- **Unexpected calls.** A model with no outcome scripted, or one whose list has run out, fails
  the test.

**`ok_response(content="hi", prompt_tokens=10, completion_tokens=5)`** builds a valid chat
completion with `usage`, including `total_tokens`.

### Router unit tests (`tests/test_router.py`)

The catalog is loaded from `tests/fixtures/catalog.yaml`. A `ProviderRegistry` holds a
`FakeProvider` registered as `"kodikrouter"`.

Each test gives the deployments one outcome each, in catalog order. Deployments that should
never be reached get no outcome, so a call to one would fail the test. The test also checks
directly that their call count is 0.

| Rows | Scenario | Expected outcome |
| ---- | -------- | ---------------- |
| 1–8 (parametrized) | 200; or 429 / 502 / 503 / 504 / timeout / connection, then 200; or 503→429→200 | Result from the deployment that succeeded |
| 9–14 (parametrized) | 400 / 401 / 402 / 403 / 404 / 500 | `RoutingFailed` at attempt 1, `retryable=False` |
| 15 | 503→400 | `RoutingFailed` 400 at attempt 2; tertiary never called |
| 16 | 503→502→504 | `RoutingFailed` with the last error: 504, `retryable=True` |
| 19 | Single-deployment alias, 503 | `RoutingFailed` after 1 attempt |
| 20 | Unknown alias | `GatewayError` 404 `model_not_found`; no provider calls |

Every test checks the following:

- **Attempts.** The `attempt_no` order, deployment name, provider, upstream `model_id`, `ok`
  flag, `status_code` and `error_kind`. `error_message` is set only on failures. `latency_ms` is
  an `int` and at least 0.
- **Calls.** Models are called in order, once each. No deployment after a success or a stop is
  called.
- **Payload.** Every attempt sends the same payload apart from `"model"`.
- **Logging (`caplog`).** Each retryable failure logs exactly one WARNING containing the request
  ID and `deployment=<name>`. Stopping failures log no fallback warning.

### End-to-end tests (`tests/test_fallback_e2e.py`)

The client request includes `"models": ["kodikrouter/auto"]` and `"route": "fallback"` on
purpose.

| Row | Upstream script | Response | Attempts | Calls (primary / secondary / tertiary) |
| --- | --------------- | -------- | -------- | -------------------------------------- |
| 2, 6, 7 | 429 / `ReadTimeout` / `ConnectError`, then 200 | 200, `model == "test-chat"`, deployment `test-chat.secondary` | 2 | 1 / 1 / 0 |
| 8 | 503, 429, 200 | 200, deployment `test-chat.tertiary` | 3 | 1 / 1 / 1 |
| 10 | 401 | 502 `server_error` / `upstream_auth_error`; the upstream message is not shown | 1 | 1 / 0 / 0 |
| 14 | 500 | 502 `upstream_error` | 1 | 1 / 0 / 0 |
| 15 | 503, then 400 naming `vendor-b/model-2` | 400 `invalid_request_error`; the model ID in the message is replaced by `test-chat` | 2 | 1 / 1 / 0 |
| 16 | 503, 502, 504 | 504 `server_error` / `upstream_timeout` | 3 | 1 / 1 / 1 |
| 17 | 200 with a plain-text body | 502 `upstream_error` | 1 | 1 / 0 / 0 |
| 18 | `LocalProtocolError` | 502 `upstream_error` | 1 | 1 / 0 / 0 |
| 20 | Unknown alias | 404 `model_not_found`, `param == "model"` | — | No upstream calls |

Every response is checked for these headers:

- `X-Request-Id` is a v4 UUID.
- `X-Gateway-Deployment` is present only on success.
- `X-Gateway-Attempts` matches the number of attempts.

Every upstream body is checked to contain no `models` key, no `route` key, and no
`kodikrouter/auto` anywhere.

## Decisions and reasoning

1. **Two test levels.** The unit tests pin the Router's own contract: attempts, logs and the
   retry decision. Those are hard to observe through HTTP. The end-to-end tests pin what a client
   actually sees: status, error mapping and headers. A regression in either layer shows up in the
   right file.
2. **Unexpected calls fail loudly with `pytest.fail`.** `pytest.fail` raises a `BaseException`,
   so a broad `except Exception` in application code can't hide it. Any call to a deployment that
   shouldn't be reached fails the test, even before the explicit call-count assertions.
3. **One upstream route keyed on the body's `"model"`.** A single `side_effect` replaces one
   route per deployment. Scripting a scenario is then one dict, and call counts and payloads are
   recorded in one place.
4. **Routing fields are sent by the client, not just left out.** The request deliberately
   includes `models`, `route` and `kodikrouter/auto`. The tests therefore prove the gateway drops
   them, rather than only showing they were never sent.
5. **Rows 17 and 18 cover failures that look retryable but aren't.** A malformed 200 and a
   `LocalProtocolError` both become a 502, but a non-retryable one. A different deployment
   wouldn't fix either problem.
6. **The fakes and the upstream helper have their own self-tests.** Later streaming and usage
   tests will rely on them. A bug in a helper would otherwise show up as confusing failures in
   unrelated tests.

## Open points / follow-ups

- **The fallback warning on the last deployment.** The WARNING still says "trying next
  deployment" after the last deployment fails. This happens in rows 16 and 19. The tests check
  that the warning exists, not its wording, so fixing the text won't break them.
- **No `X-Gateway-Attempts` on the unknown-model 404.** The test now asserts that the header is
  absent, which locks in the current behaviour.
- **Remaining coverage gaps in `app/providers/`, outside this commit's scope.**
  - `openai_compat.py`: HTTP errors while reading a streaming error body, or in the middle of a
    stream; and an upstream error body without a string message.
  - `registry.py`: registering a duplicate provider, looking up an unknown provider, and
    `names()`.
- **`FakeProvider.stream()` is not scripted yet.**

## Next steps

- Streaming with fallback, retrying only before the first chunk reaches the client. This will
  reuse `FakeProvider` (once `stream()` is scripted) and `mock_chat_upstream`.
- Record usage per request, including the attempts and the serving deployment.
