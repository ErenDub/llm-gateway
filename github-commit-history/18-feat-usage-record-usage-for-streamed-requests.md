# feat(usage): record usage for streamed requests

## Commit message

```
feat(usage): record usage for streamed requests

- every streamed request recorded exactly once: failures before the first
  chunk in the endpoint, started streams in the generator's finally
- tokens taken from the raw upstream usage chunk, so billing works even when
  the client didn't ask for usage
- ttft_ms and total latency recorded; cancelled flag on client disconnect;
  stream_interrupted on mid-stream upstream errors
- recording uses its own session and is shielded from cancellation (fail-open)
- tests cover completed, fallback, no-usage, pre-stream failure and mid-stream error
```

## Summary

Streamed requests used to leave no trace in the database. Now each one writes one `requests` row
and one `request_attempts` row per deployment tried, like non-streaming requests do.

A streamed request can end in two places, and each writes its own record:

- **Before the stream** (unknown alias, or every attempt failed): nothing has been sent, so the
  service records the failure and raises a normal JSON error.
- **After the stream started**: the relay generator records it in its `finally`, after closing
  the upstream.

There are five parts:

- **Stats.** `StreamStats` collects what the relay sees: first-chunk time, last usage, error,
  cancelled and completed.
- **Relay.** `stream_chunks` turns the stats into a `UsageRecord` and writes it in a shielded
  task.
- **Response.** `StreamRelayResponse` makes sure the generator is closed, including after a
  client disconnect.
- **Service.** `open_chat_stream` records failures with the same code as the non-streaming path.
- **Tests.** 8 new end-to-end tests that read the rows back.

Checks run before committing:

- `uv run pytest`: 274 passed. That is the 266 existing tests plus 8 new ones.
- `uv run ruff check .` and `ruff format --check .`: clean.
- `uv run mypy app`: strict, clean (45 source files).
- `uv run mypy --strict tests`: **1 error** in `test_provider_registry.py:43`
  (`list[FakeProvider]` is not accepted as `Iterable[Provider]`). This commit does not touch
  that file.

## Structure

```
llm-gateway/
└── backend/
    ├── app/
    │   ├── api/v1/chat.py          # changed: passes stats, session factory and key to the relay
    │   ├── db/session.py           # changed: get_session_factory dependency
    │   ├── routing/
    │   │   ├── router.py           # changed: measures first_chunk_at
    │   │   └── types.py            # changed: StreamHandle.first_chunk_at
    │   ├── services/
    │   │   ├── chat.py             # changed: open_chat_stream, shared failure recording
    │   │   └── streaming.py        # changed: StreamStats, recording, StreamRelayResponse
    │   └── usage/recorder.py       # changed: UsageRecord.cancelled
    └── tests/
        ├── conftest.py             # changed: overrides get_session_factory
        └── test_streaming_usage.py # new: 8 end-to-end recording tests
```

## Changes by area

### Stats and relay (`app/services/streaming.py`)

`StreamStats` fields are filled in as the stream is relayed:

| Field | Set when |
| ----- | -------- |
| `started_at` | Just before the upstream is opened |
| `first_chunk_at` | The router's measured time of the first chunk |
| `usage` | Any raw chunk has a `usage` dict; the last one wins, taken before sanitizing |
| `error_message` | A mid-stream `error` chunk or a `ProviderError` |
| `cancelled` | `CancelledError` or `GeneratorExit` |
| `completed` | The upstream ended normally |

The row written for a started stream:

| Column | Value |
| ------ | ----- |
| `stream` | true |
| `status_code` | 200, because the response had already started |
| `final_deployment` | the serving deployment, which also sets the price |
| tokens | from `stats.usage`, or 0/0 if none was seen |
| `ttft_ms`, `latency_ms` | from request start to first chunk, and to the time of recording |
| `cancelled` | true if the client disconnected |
| `error_type`, `error_message` | `stream_interrupted` and the upstream message, only on a mid-stream error |

### Response (`StreamRelayResponse`)

Starlette does not close the body iterator if the client disconnects while a chunk is being
sent. The generator is left suspended, so its `finally` does not run: the upstream stays open
and nothing is recorded. `StreamRelayResponse` closes the generator after the response ends. If
the generator never started, it advances it once first, so that the `finally` exists to run.

### Pre-stream failures (`app/services/chat.py`)

- `open_chat_stream` wraps `Router.open_stream` and records only if it fails.
- `_route` became `_record_routing_failure`, shared by both paths. Non-streaming behaviour is
  unchanged.
- An unknown alias records a 404 with no attempts.
- These rows are written with the request session, as in the non-streaming path.

### Recorder and session

- `UsageRecord.cancelled` defaults to false and is stored on `RequestLog.cancelled`. The column
  already existed, so there is no migration.
- `get_session_factory` returns `SessionLocal`. The tests override it, so relay writes stay
  inside the rolled-back test transaction.

### Tests (`test_streaming_usage.py`)

| Test | What's checked |
| ---- | -------------- |
| Completed stream, without and with `include_usage` | 1000/500 tokens, cost `0.00200000`, TTFT and latency; the client sees usage only if it asked |
| Primary 503, secondary serves | Secondary prices (`0.00125000`), 2 attempts |
| No usage chunk | Tokens 0, cost 0, status 200 |
| All three deployments fail | JSON 503, one row with `upstream_unavailable`, 3 attempts |
| Unknown alias | 404, no attempts |
| Mid-stream error, before and after usage | `stream_interrupted`, with the tokens known so far |

Every test asserts exactly one `requests` row. With the write removed from the relay's
`finally`, 7 of the 8 tests failed; the unknown-alias one passed, as it is recorded elsewhere.

## Decisions and reasoning

1. **Read usage from the raw chunk.** The sanitizer drops `usage` when the client did not ask
   for it, so it has to be read before that.
2. **Write in a separate shielded task.** Starlette cancels through a cancel scope, so every
   `await` in the `finally` can be cancelled again. The task carries on regardless, and a set
   keeps a reference to it until it finishes.
3. **Own session for the relay.** The write happens after the endpoint has returned, so it does
   not rely on the request session.
4. **Fail-open.** A failed write is logged and never breaks the response.
5. **Status 200 for interrupted streams.** It is what the client received. `error_type` marks
   the failure.

## Open points / follow-ups

- **A disconnected stream is usually billed as 0.** Usage arrives at the end of the stream, so a
  client that leaves early is recorded with no tokens, though the upstream may still charge.
  Estimating tokens (`usage_estimated` already exists) would close the gap.
- **No test for client disconnects.** `cancelled=True` and `StreamRelayResponse` were checked
  with temporary tests only.
- **Rejected requests are not recorded.** Auth and request validation failures never reach the
  handler, for streaming and non-streaming alike.
- **Shutdown can lose a write.** Nothing waits for pending recording tasks before the database
  engine is disposed.
- **The client still sees a normal end after a mid-stream error.** It is now recorded, but the
  stream still finishes with `data: [DONE]`.

## Next steps

- Add a permanent disconnect test.
- Decide whether to estimate tokens for interrupted and cancelled streams.
- Decide how a mid-stream error should reach the client.
