# feat(chat): stream SSE with first-chunk fallback

## Commit message

```
feat(chat): stream SSE with first-chunk fallback

- stream=true returns OpenAI-format SSE chunks ending with data: [DONE]
- router opens each deployment's stream and waits for the first chunk before
  committing, so fallback still works until output reaches the client
- an error event or empty stream before the first chunk is a normal ProviderError
- upstream always asked for include_usage; usage forwarded only if the client asked
- every chunk sanitized (alias as model, no upstream internals)
- provider gains open_stream/aclose so the upstream is closed safely from the
  response task; X-Gateway-* headers on streams; JSON errors if all deployments fail
```

## Summary

`POST /v1/chat/completions` used to reject `stream: true` with a 400. It now streams.

The hard part is fallback. Once the first byte reaches the client, the gateway can no longer
switch deployments. So the router opens a deployment's stream and reads its first chunk before
it commits. If opening fails, the stream is empty, or the first event is an error, that counts
as an ordinary failed attempt and the router tries the next deployment. Only after a first chunk
arrives does the endpoint return a `StreamingResponse`. Before that point, every failure is a
normal JSON error, because nothing has been sent.

There are five parts:

- **Provider.** `open_stream` returns an `UpstreamStream` that the caller closes. The old
  `stream()` context manager is now a thin wrapper around it.
- **Router.** `Router.open_stream` does the fallback loop and returns a `StreamHandle` with the
  first chunk already read.
- **Relay.** `app/services/streaming.py` turns the handle into sanitized SSE bytes and always
  closes the upstream.
- **Endpoint.** The `stream` branch of `create_chat_completion` builds the `StreamingResponse`
  and its headers.
- **Tests.** 12 new tests, using real-shaped KodikRouter chunks from the existing fixture.

Checks run before committing:

- `uv run pytest`: 266 passed. That is the 254 existing tests plus 12 new ones.
- `uv run ruff check .` and `ruff format --check .`: clean.
- `uv run mypy app`: strict, clean (45 source files).

## Structure

```
llm-gateway/
└── backend/
    ├── app/
    │   ├── api/v1/
    │   │   └── chat.py            # changed: stream branch, guard removed
    │   ├── providers/
    │   │   ├── __init__.py        # changed: exports UpstreamStream
    │   │   ├── base.py            # changed: UpstreamStream protocol, Provider.open_stream
    │   │   └── openai_compat.py   # changed: open_stream; stream() wraps it
    │   ├── routing/
    │   │   ├── router.py          # changed: Router.open_stream
    │   │   └── types.py           # changed: StreamHandle
    │   └── services/
    │       ├── chat.py            # changed: gateway_error_from_routing is now public
    │       └── streaming.py       # new: sse_event, SSE_DONE, stream_chunks
    └── tests/
        ├── fakes.py                       # changed: FakeProvider.open_stream stub
        ├── upstream.py                    # changed: sse_response, sample_stream_chunks
        ├── test_chat_completions.py       # changed: old "stream → 400" test replaced
        ├── test_provider_kodikrouter.py   # changed: open_stream tests
        └── test_streaming_smoke.py        # new: 6 end-to-end streaming tests
```

## Changes by area

### Provider (`app/providers/`)

- `UpstreamStream` is a Protocol with a read-only `chunks` property (an async iterator of parsed
  SSE chunks) and `async aclose()`.
- `OpenAICompatibleProvider.open_stream(model_id, payload)`:
  - builds the payload with `stream=True` and sends it with `build_request` and
    `client.send(request, stream=True)`;
  - on a non-2xx status, reads the body, closes the response and raises the mapped
    `ProviderError` before returning;
  - otherwise returns an `UpstreamStream` whose `chunks` come from `iter_sse_json`, with the
    same mapping as before (timeouts, transport errors and malformed chunks become
    `ProviderError`);
  - keeps the missing-key check and the `LocalProtocolError` handling.
- `aclose()` closes the chunk generator first and then the response. A second call does
  nothing.
- `stream()` opens through `open_stream`, yields `chunks`, and always calls `aclose()`. The
  existing tests for it pass unchanged.

### Router (`app/routing/`)

`Router.open_stream(alias, payload, request_id)` returns a `StreamHandle(deployment, attempts,
first_chunk, upstream)`.

- The alias is looked up first. An unknown alias raises `model_not_found` with no attempts.
- The payload is copied, stripped of `models` and `route`, and forced to `stream=True` and
  `stream_options={"include_usage": True}`. The caller's dict is not changed.
- For each candidate deployment, in order: open the stream, then read the first chunk.

| First-chunk outcome | Result |
| ------------------- | ------ |
| Normal chunk | Ok `Attempt`, latency measured to the first chunk; the handle is returned with the upstream still open |
| Stream ends with no chunk | `ProviderError` with `kind="http"`, status 502, `retryable=False` (the same as a non-JSON body) |
| Chunk has an `error` key | `ProviderError` with `kind="http"`; status is `error["code"]` if it is an int, else 502; message is `error["message"]` |
| `ProviderError` while opening or reading | Used as is |

- On a `ProviderError`, the router records a failed `Attempt` and stops if `err.retryable` is
  false. Otherwise it logs a WARNING with `request_id` and tries the next deployment. The retry
  decision uses `err.retryable` only.
- If anything fails after the upstream was opened, including cancellation, the upstream is
  closed before the error propagates.
- If every deployment fails, it raises `RoutingFailed(last_error, attempts)`.

### Relay (`app/services/streaming.py`)

- `sse_event(data)` returns `data: <compact JSON>\n\n` as UTF-8 bytes, with
  `separators=(",", ":")` and `ensure_ascii=False`.
- `SSE_DONE` is `b"data: [DONE]\n\n"`.
- `stream_chunks(handle, alias, include_usage, request_id)`:
  - sends the sanitized first chunk, unless `sanitize_chunk` returns `None`;
  - sends each later chunk sanitized, skipping `None` results;
  - on a chunk with an `error` key, logs a WARNING with the request id and deployment, and stops;
  - on a `ProviderError` while iterating, logs a WARNING and stops;
  - always sends `SSE_DONE` at the end and always awaits `upstream.aclose()` in a `finally`,
    including when the client disconnects.
- It has no FastAPI imports.

### Endpoint (`app/api/v1/chat.py`)

- The "Streaming is not supported yet" guard and its comment are gone.
- With `stream: true`, the endpoint calls `router.open_stream(...)`. On `RoutingFailed` it raises
  `gateway_error_from_routing(...)`. That helper is the same alias-rewriting error mapping the
  non-streaming path uses, now made public. The error is plain JSON and carries
  `X-Gateway-Attempts`.
- On success it returns a `StreamingResponse` with `text/event-stream` and these headers:

| Header | Value |
| ------ | ----- |
| `Cache-Control` | `no-cache` |
| `X-Accel-Buffering` | `no` |
| `X-Gateway-Deployment` | serving deployment name |
| `X-Gateway-Attempts` | number of upstream attempts |

- `include_usage` for the relay is `bool(request.stream_options and
  request.stream_options.include_usage)`.
- `RequestIdMiddleware` was already pure ASGI and only edits the response-start headers, so
  `X-Request-Id` reaches streams without buffering. No change was needed.
- The non-streaming path is unchanged.

### Tests

| File | Tests | What's checked |
| ---- | ----- | -------------- |
| `test_provider_kodikrouter.py` | 5 | Chunks arrive in order with the right payload; non-2xx raises before returning and closes the response (503 and 400); `aclose` closes exactly once when called twice; a missing key sends no request |
| `test_chat_completions.py` | +1 net | The old "stream → 400" test is replaced by an SSE headers/body test and a JSON-error-on-routing-failure test |
| `test_streaming_smoke.py` | 6 | See below |

Smoke tests, using the three real-shaped chunks from `kodikrouter_samples.json`:

- 3-chunk stream: 200, `text/event-stream`, the three gateway headers, `data:` events ending in
  `[DONE]`, `model == "test-chat"` on every chunk, no `provider`, `openrouter_metadata` or
  `native_finish_reason`, and the upstream request had `stream` true and `include_usage` true.
- Usage reaches the client only when it sent `include_usage=true`. Without it, the final chunk's
  choices are still sent and `usage` is not.
- Primary 503 on open: the secondary serves, with 2 attempts.
- Primary error first event with `code: 503`: the secondary serves.
- Primary 400: a JSON 400 (not SSE) with 1 attempt.
- All three deployments fail (503, 429, 503): a JSON 503 with 3 attempts.

Test helpers: `tests/upstream.py` gains `sample_stream_chunks()` and `sse_response(chunks)`. The
SSE response is an ordinary `httpx.Response`, so it works as a per-model outcome in the existing
`mock_chat_upstream`. `FakeProvider` gains an `open_stream` stub that raises
`NotImplementedError`, like its `stream` stub, so it still satisfies `Provider`.

## Decisions and reasoning

1. **Commit to a deployment only after the first chunk.** The brief allows fallback only before
   output reaches the client. Reading the first chunk inside the router makes "opening failed",
   "empty stream" and "error event" all count as pre-output failures.
2. **An empty stream is non-retryable.** It is treated the same way as an upstream body that is
   not JSON: a broken response, not a transient failure, so it does not fall back. An `error`
   first event follows the normal rules instead: 429, 502, 503 and 504 fall back, anything else
   stops.
3. **Ask upstream for usage every time.** The router forces `include_usage` upstream so the
   usage-recording commit can count tokens for every stream. Whether the client sees usage is
   decided separately, in `sanitize_chunk`, by what the client asked for.
4. **Close the upstream in the response task.** `StreamingResponse` runs the generator after the
   endpoint returns, so a `with` block around the stream in the endpoint would close it too
   early. `open_stream` returns an object that `stream_chunks` closes in a `finally`, so the
   upstream is also closed when the client disconnects.
5. **A pure-ASGI middleware stays as is.** It was already compatible with streaming, so there was
   nothing to switch.
6. **Make `gateway_error_from_routing` public.** The endpoint and the service both need the
   alias rewrite that hides the upstream `model_id`. Importing a private name across modules
   would have been worse than renaming it.
7. **Return type `Response`.** The endpoint returns either JSON or a stream, and a `Response`
   annotation stops FastAPI from building a response model for it.

## Open points / follow-ups

- **A mid-stream failure ends the stream quietly.** An error chunk after the first, or a
  `ProviderError` while iterating, is logged and then the stream stops with `data: [DONE]`. The
  client sees what looks like a normal end. This is deliberate for now; proper handling is a
  later commit.
- **Usage is not recorded for streams.** Success and error outcomes of streaming requests write
  no usage rows yet. This is the next commit.
- **An error chunk with no int `code` becomes a retryable 502.** The router falls back on it. If
  a real upstream sends such errors for a permanent problem, that costs extra attempts.
- **No direct unit tests for `Router.open_stream` and `stream_chunks`.** They are covered through
  the end-to-end smoke tests only. The full matrix is planned for a later commit.
- **The chunk fixtures are reconstructed, not captured.** The same caveat as in the sanitizer
  commit applies.
- **`mypy` was run on `app` only.** The test files are not type-checked in this run.

## Next steps

- Full streaming test matrix, including edge cases and the router and relay as units.
- Record usage for streams: tokens from the final chunk, plus the attempts and any mid-stream
  failure.
- Decide how a mid-stream error should reach the client.
