# test(streaming): verify streamed usage and fallback

## Commit message

```
test(streaming): verify streamed usage and fallback

- router stream tests: every retryable error before the first chunk falls back
  (on open, while reading the first chunk, or an error event); non-retryable,
  empty and malformed streams stop; last error returned when all fail
- after the first chunk: mid-stream errors and timeouts end the stream with
  [DONE] and never call another deployment; disconnect sets cancelled
- SSE format, [DONE] last, first chunk preserved, alias as model, sanitized
  chunks, include_usage on/off, unicode unescaped
- upstream closed exactly once on every path; one usage record per request
```

## Summary

The previous two commits added streaming with first-chunk fallback, then usage recording for
streams. This commit adds the full streaming test matrix they left open. It contains only tests.
No application code changed.

There are four parts:

- **Scripted streams.** `FakeProvider` can now open fake upstream streams that yield chunks,
  raise at any point or hang, and that count how often they were closed.
- **Router unit tests.** `Router.open_stream` runs directly against `FakeProvider` (matrix rows
  A1–A12), with no HTTP and no app.
- **Relay unit tests.** `stream_chunks` runs over a fake upstream and writes real rows to the
  test database.
- **End-to-end tests.** Requests go through `POST /v1/chat/completions` with a real API key and a
  mocked upstream.

Checks run before committing:

- `make test`: 332 passed. That is the 274 existing tests plus 58 new ones: 8 fake self-tests,
  24 router tests, 10 relay tests and 16 end-to-end tests.
- `make lint`: clean (ruff, `mypy app` strict on 45 source files, frontend eslint).
- `ruff format --check .`: clean.
- `uv run mypy --strict tests`: **1 error** in `test_provider_registry.py:43`
  (`list[FakeProvider]` is not accepted as `Iterable[Provider]`). It was there before, and this
  commit does not touch that file.
- Pyrefly on the six changed test files: 0 errors.
- Coverage, measured once with `uv run --with pytest-cov`, with branches. `pytest-cov` was not
  added as a dependency.

| File | Coverage | Uncovered |
| ---- | -------- | --------- |
| `app/routing/router.py` | 100% | none |
| `app/services/streaming.py` | 98% | line 44: `ttft_ms()` returning `None`; `stream_chunks` always sets the first-chunk time before using it |
| `app/services/sanitize.py` | 95% | line 30: a payload whose `choices` is not a list |

## Structure

```
llm-gateway/
└── backend/
    └── tests/
        ├── fakes.py                 # changed: FakeUpstreamStream, Hang, open_stream, make_stream
        ├── helpers.py               # changed: parse_sse
        ├── test_fakes.py            # changed: 8 stream self-tests
        ├── test_router_stream.py    # new: 24 Router.open_stream unit tests
        ├── test_stream_chunks.py    # new: 10 relay unit tests
        └── test_streaming_e2e.py    # new: 16 end-to-end tests
```

## Changes by area

### Test helpers

**`tests/fakes.py`**

- **Stream outcomes.** For `open_stream`, an outcome is either a `ProviderError` raised on open,
  or a list of steps.
- **Steps.** A chunk dict is yielded. A `ProviderError` is raised at that point, so a read
  timeout is just `kind="timeout"`. A `Hang` blocks until the reader is cancelled.
- **`FakeUpstreamStream`.** It tracks `closed` and `close_count`. `close_count` counts every
  `aclose()` call, so a double close is visible. `FakeProvider.streams` keeps every stream it
  opened.
- **Wrong outcome.** Calling `chat()` on scripted steps, or `open_stream()` on a chat body,
  fails the test.
- **`make_stream(texts, usage=None, final_with_choices=True)`.** It builds chunks from the
  recorded KodikRouter samples. Like KodikRouter, the usage chunk repeats the finish choice.

**`tests/helpers.py`: `parse_sse(body)`**

It checks that every event is exactly `data: <single line>` followed by a blank line, and
returns `(chunks, done_seen, anything_after_done)`.

### Router tests (`test_router_stream.py`)

| Row | Scripted | Expected |
| --- | -------- | -------- |
| A1 | OK | primary serves |
| A2 | 429, 502, 503, 504 on open | fallback |
| A3 | timeout, connection error on open | fallback |
| A4 | timeout reading the first chunk | fallback |
| A5 | first event is an error with code 503 | fallback |
| A6 | first event is an error with code 400 | stop |
| A7 | 400, 401, 402, 403, 404, 500 on open | stop |
| A8 | empty stream | stop, non-retryable 502 |
| A9 | malformed first chunk | stop, non-retryable 502 |
| A10 | 503 then 400 | stop at attempt 2 |
| A11 | 503, 502, 504 | all fail, last error 504 |
| A12 | unknown alias | `model_not_found`, no calls |

A10 and A11 run twice, with errors raised on open and sent as first events. A further test
cancels the router while it reads the first chunk: the upstream is closed and nothing falls
back.

Each test checks the handle or the error, every attempt, which models were called, that the
upstream was asked for `include_usage`, and that each failed stream was closed exactly once. A
serving stream is left open for the caller.

### Relay tests (`test_stream_chunks.py`)

| Test | What's checked |
| ---- | -------------- |
| B1 error chunk, B2 read timeout | Content, then `[DONE]`; `stream_interrupted`; later steps not relayed |
| B3 close after the first and second event | No `[DONE]`, row has `cancelled` true |
| Cancel while waiting on the upstream | Upstream closed and row written under a cancel scope |
| Client gone before the body starts | `StreamRelayResponse` still closes and records |
| Usage with `include_usage` off | Tokens stored, no `usage` in any event |
| C5 usage-only chunk | Skipped; tokens still stored |
| Usage-only first chunk | Only `[DONE]` sent; tokens stored |
| C6 Georgian text | Sent unescaped |

Every test asserts that the upstream was closed once and that there is exactly one `requests`
row.

### End-to-end tests (`test_streaming_e2e.py`)

| Test | What's checked |
| ---- | -------------- |
| A1 with C1–C3 and C7, usage off and on | Headers, SSE format, `[DONE]` last, full content, alias as model, no upstream-only fields or `cost` |
| A2 and A5 | Secondary serves, 2 attempts |
| A6, A7 (401) and A11 | JSON errors, not SSE, with the right status, code and attempt count |
| C4 | No `usage` when not asked; exactly one, without cost fields, when asked |
| B1 | Stream ends with `[DONE]`; the secondary is never called |
| `parse_sse` self-tests | Trailing events and malformed events are caught |

The database checks reuse `_post`, `_only_row` and `_attempts` from `test_streaming_usage.py`.

## Decisions and reasoning

1. **Test three layers.** The router tests cover every routing row cheaply, the relay tests
   reach paths that HTTP can't script (cancellation, early disconnect), and the end-to-end tests
   check what the client actually receives.
2. **Real database for the relay.** "Exactly one row" is only meaningful with real writes.
3. **Cancel through a cancel scope.** Starlette cancels that way on disconnect, so later awaits
   in the `finally` are cancelled too. This checks that the usage write is shielded.
4. **Check that the tests can fail.** The code already existed, so the new tests passed on the
   first run. The router, relay, sanitizer and endpoint were deliberately broken in a scratch
   copy, and each break made at least one test fail.

## Open points / follow-ups

- **A wrong-shaped first chunk is accepted.** A first chunk such as `{"foo": "bar"}` has no
  `error` key, so the router commits to that deployment. A9 covers only an unparseable chunk.
- **Not every retryable error is tried at every stage.** All of them are tried on open. While
  reading the first chunk only a timeout is tried, and as a first event only 502, 503 and
  504, not 429.
- **The mid-stream timeout is tested at the relay only.** The end-to-end "never calls another
  deployment" check uses an error event.
- **Overlap with `test_streaming_smoke.py`.** The new end-to-end file covers much the same
  ground.
- **Private names used by tests.** `_post`, `_only_row`, `_attempts` and
  `streaming._pending_writes`.
- **The chunk fixtures are reconstructed, not captured.** The same caveat as in earlier commits
  applies.

## Next steps

- Decide whether the router should reject a first chunk without `choices`.
- Decide how a mid-stream error should reach the client.
- Decide whether to estimate tokens for interrupted and cancelled streams.
