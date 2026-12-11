# feat(providers): add provider interface and KodikRouter client

## Commit message

```
feat(providers): add provider interface and KodikRouter client

- Provider protocol with chat and stream; ProviderError with kind and retryable flag
- single retry rule: timeout, connection, 429, 502, 503, 504 (500 intentionally not retried)
- OpenAI-compatible httpx provider: shared client, connect/read timeouts,
  upstream errors mapped to ProviderError, models/route params stripped
- streaming opens and checks status before yielding; SSE parser skips keep-alives
- provider registry built at startup, validated against the catalog, closed on shutdown
- respx tests for success, every error class, timeouts and streaming
```

## Summary

This commit adds the upstream layer: everything the gateway needs to talk to KodikRouter, behind
a provider interface. Nothing in the public API calls it yet. It is the building block that
`POST /v1/chat/completions` will use for fallback and retries in the next commit.

There are four parts:

- **Interface and error model.** A `Provider` protocol, and a single `ProviderError` type that
  says what failed (`timeout`, `connection` or `http`) and whether it may be retried.
- **SSE parser.** A pure async function that turns `data:` lines into JSON chunks.
- **OpenAI-compatible client.** One shared `httpx.AsyncClient` per provider, for normal and
  streaming chat completions.
- **Registry.** Built at startup, checked against the catalog, and closed on shutdown.

The retry rule lives in one function, `is_retryable`. The fallback logic will ask the error
whether it is retryable instead of repeating the status list somewhere else.

Checks run before committing:

- `uv run pytest`: 142 passed. That is the 100 existing tests plus 13 retry-rule tests, 8 SSE
  parser tests and 21 provider tests.
- `uv run ruff check .` and `ruff format --check .`: clean.
- `uv run mypy app`: strict, clean (35 source files).
- `uv run mypy --strict tests`: clean (16 source files).
- Type check: mypy confirms that `OpenAICompatibleProvider` satisfies the `Provider` protocol,
  including the `stream` context manager.

## Structure

```
llm-gateway/
├── .env.example                       # UPSTREAM_CONNECT_TIMEOUT, UPSTREAM_READ_TIMEOUT
└── backend/
    ├── app/
    │   ├── config.py                  # upstream_connect_timeout, upstream_read_timeout
    │   ├── main.py                    # lifespan builds, validates and closes the registry
    │   ├── api/
    │   │   └── deps.py                # get_providers(request)
    │   └── providers/
    │       ├── __init__.py            # new: exports the interface and error model
    │       ├── base.py                # new: retry rule, ProviderError, Provider protocol
    │       ├── sse.py                 # new: iter_sse_json
    │       ├── openai_compat.py       # new: OpenAICompatibleProvider (chat + stream)
    │       └── registry.py            # new: ProviderRegistry, build_registry
    └── tests/
        ├── conftest.py                # dummy upstream key/base URL; registry on the test app
        ├── test_provider_errors.py    # new: 13 tests
        ├── test_sse.py                # new: 8 tests
        └── test_provider_kodikrouter.py  # new: 21 tests (respx, never the real API)
```

## Changes by area

### Interface and retry rule (`app/providers/base.py`)

| Name | Purpose |
| ---- | ------- |
| `ErrorKind` | `Literal["timeout", "connection", "http"]` |
| `RETRYABLE_STATUS` | `frozenset({429, 502, 503, 504})` |
| `is_retryable(status_code, kind) -> bool` | `True` for `timeout` and `connection`, and for `http` with a status in `RETRYABLE_STATUS`; `False` for everything else |
| `ProviderError` | Fields `provider`, `status_code`, `kind`, `message`, `retryable`. `retryable` is computed with `is_retryable` in `__init__` |
| `Provider` | Protocol: `name`, `async chat(...)`, `stream(...)` returning an async context manager over an async iterator of chunks, `async aclose()` |

`str(ProviderError)` reads like `kodikrouter http 502 (retryable): bad gateway`.

The module docstring states the retry rules: retry only on timeouts, connection errors and 429,
502, 503, 504, and only before any output reaches the client. HTTP 500 is intentionally not
retried, because it is not in the brief's list.

### SSE parser (`app/providers/sse.py`)

`iter_sse_json(lines)` is a pure async generator with no HTTP inside, so it can be tested with a
plain list of strings.

| Input line | Result |
| ---------- | ------ |
| Empty, or starting with `:` (comment / keep-alive) | Skipped |
| `event:`, `id:`, `retry:` | Skipped |
| `data: {...}` or `data:{...}` | Prefix and whitespace stripped, then `json.loads` |
| `data: [DONE]` | Iteration stops; nothing after it is read from the input |
| Invalid JSON | `ValueError` including the line's text, cut to 80 characters |
| Valid JSON that is not an object | `ValueError` (the function promises `dict` chunks) |

A chunk that contains an `error` object is yielded unchanged. Handling errors in the middle of a
stream belongs to the chat endpoint.

### OpenAI-compatible client (`app/providers/openai_compat.py`)

`OpenAICompatibleProvider(name, base_url, api_key, connect_timeout, read_timeout)`:

- **Client:** one `httpx.AsyncClient` with the base URL, `Authorization: Bearer <api_key>`, and
  `httpx.Timeout(connect=..., read=..., write=10, pool=5)`.
- **`_build_payload`:** copies the input dict, sets `model` to the upstream model id and removes
  `models` and `route`. The caller's dict is never changed.
- **`chat`:** `POST /chat/completions` with `stream` forced to `False` and `stream_options`
  removed; returns the JSON body on 2xx.
- **`stream`:** an `@asynccontextmanager`. It sends the request with `stream` set to `True`
  through `client.stream(...)`. On a non-2xx status it reads the body and raises
  `ProviderError` before yielding anything. On 2xx it yields the parsed chunks.
- **`aclose`:** closes the client.

Error mapping is done in one helper, `_map_error`, which both `chat` and `stream` use:

| Cause | `kind` | `status_code` | `message` |
| ----- | ------ | ------------- | --------- |
| `httpx.TimeoutException` | `timeout` | `None` | `upstream timeout: <ExceptionClass>` |
| Other `httpx.TransportError` | `connection` | `None` | `upstream connection error: <ExceptionClass>` |
| Non-2xx response | `http` | Response status | `error.message` from the body if present, else the response text; cut to 500 characters |

Timeouts are checked first, because in httpx a timeout is a kind of transport error and would
otherwise be labelled a connection error.

For streaming, transport errors are mapped both when the request is opened and while chunks are
read. Errors while reading surface where the caller iterates, not inside the context manager, so
the chunk iterator is wrapped in `_iter_chunks`, which does the same mapping. The response is
always closed when the context exits: after a normal end, an error or a cancellation.

Each upstream response is logged at DEBUG with provider, model, status and latency in ms.

### Registry (`app/providers/registry.py`)

| Name | Behaviour |
| ---- | --------- |
| `ProviderRegistry.register(provider)` | Adds a provider; a duplicate name raises `ValueError` |
| `ProviderRegistry.get(name)` | Returns the provider, or raises `KeyError` naming the unknown provider and listing the registered ones |
| `ProviderRegistry.names()` | Set of registered names |
| `ProviderRegistry.aclose_all()` | Closes every provider |
| `build_registry(settings)` | Registers `kodikrouter` with the base URL, key and timeouts from settings |

### Settings (`app/config.py`, `.env.example`)

| Setting | Env variable | Default |
| ------- | ------------ | ------- |
| `upstream_connect_timeout` | `UPSTREAM_CONNECT_TIMEOUT` | `5.0` seconds |
| `upstream_read_timeout` | `UPSTREAM_READ_TIMEOUT` | `60.0` seconds (max wait between received bytes, also while streaming) |

### App startup (`app/main.py`)

- `lifespan` reads the settings once and passes them to `_load_catalog_or_fail(settings)` and
  the new `_build_registry_or_fail(settings, catalog)`.
- If `KODIKROUTER_API_KEY` is empty, a WARNING is logged and startup continues, so tests and
  admin-only use still work.
- If the catalog uses a provider that isn't registered, startup fails with a `RuntimeError`
  listing the missing providers and the registered ones.
- The registry is stored on `app.state.providers`.
- On shutdown, `registry.aclose_all()` and `engine.dispose()` run in a `finally` block, so they
  also run when shutdown is interrupted by an error.

### Dependencies (`app/api/deps.py`)

`get_providers(request) -> ProviderRegistry` returns `app.state.providers`, in the same way as
`get_catalog`.

### Tests

`tests/conftest.py`:

- `test_settings` uses the dummy key `test-upstream-key` and the base URL
  `https://upstream.test/v1`.
- The `app` fixture is now async. It puts a registry on `app.state.providers` and closes it after
  each test. The test files that override `app` didn't need any changes.

`tests/test_provider_errors.py` (13 tests):

| Area | What is checked |
| ---- | --------------- |
| `is_retryable` (12 cases) | 400, 401, 402, 403, 404, 500 → `False`; 429, 502, 503, 504 → `True`; `timeout` and `connection` → `True` |
| `ProviderError` | `retryable` is computed, and `str()` has the expected format |

`tests/test_sse.py` (8 tests): normal chunks, blank lines between events, `: keep-alive`
comments, other SSE fields, `[DONE]` stopping without reading further (checked by recording
which lines were read), `data:{...}` without a space, invalid JSON, a non-object JSON value, and
an `error` chunk yielded unchanged.

`tests/test_provider_kodikrouter.py` (21 tests). All requests go through a respx mock of
`https://upstream.test/v1`; any request that isn't mocked fails the test instead of going out.

| Area | What is checked |
| ---- | --------------- |
| `chat` success | Returns the JSON. The sent request has the upstream model id, `stream: false` (the input had `stream: true`), the test key in the Authorization header, and no `models` or `route`. The input dict is unchanged |
| Retryable statuses (4 cases) | 429, 502, 503, 504 → retryable `ProviderError`, kind `http`, correct status and provider |
| Non-retryable statuses (6 cases) | 400, 401, 402, 403, 404, 500 → not retryable; message taken from the OpenAI-style error body |
| Plain-text error body | A 600-character body becomes its first 500 characters |
| `ReadTimeout` | Kind `timeout`, retryable, no status |
| `ConnectError` | Kind `connection`, retryable, no status |
| No key leak (4 cases) | JSON error body, text error body, timeout, connection error: the key appears neither in `str(error)` nor in `error.message` |
| `stream` success | 3 chunks, a `: keep-alive` line and `[DONE]` → 3 dicts in order; the sent body has `stream: true`, the upstream model, and no `models` or `route` |
| `stream` error on open (2 cases) | 503 (retryable) and 400 (not retryable) raise before any chunk is yielded, with the body's message |

The provider fixture uses 1-second timeouts, so no test waits on the 60-second default.

## Decisions and reasoning

1. **One retry rule in one place.** `is_retryable` is the only place that knows which failures
   may be retried, and `ProviderError` computes `retryable` once. The fallback logic only reads
   the flag, so the rule can't drift between call sites.
2. **500 is not retried.** The brief lists exactly 429, 502, 503, 504 plus timeouts and
   connection errors. A 500 often means the request itself breaks the upstream, so sending it to
   another deployment is not obviously safe. The docstring records this choice.
3. **A protocol, not a base class.** `Provider` is a `typing.Protocol`, so tests and future
   providers only need the right shape. mypy checks that the real client matches it.
4. **One shared HTTP client per provider.** Reusing the connection pool avoids a new TLS
   handshake on every request. The registry owns the clients, and the app lifespan closes them.
5. **Errors on open are raised before anything is yielded.** Retries are only allowed before any
   output reaches the client. Raising a failed status before the first chunk lets the fallback
   logic try the next deployment while nothing has been sent yet.
6. **Mid-stream transport errors are wrapped in the iterator.** Exceptions raised while the
   caller reads chunks don't pass through the context manager's `except`, so the iterator itself
   maps them. Callers only ever see `ProviderError`.
7. **The API key never reaches errors or logs.** Timeout and connection messages only contain the
   exception's class name, not its full text, and logs carry only status and latency. Tests check
   this for every error class.
8. **`models` and `route` are stripped.** Fallback is implemented in the gateway; KodikRouter's
   own routing params are never forwarded, even if a client sends them.
9. **`stream_options` is removed in `chat` but passed through in `stream`.** OpenAI-style APIs
   reject `stream_options` when `stream` is false. For streaming, the chat endpoint decides
   whether to request usage, so the provider doesn't add or remove it.
10. **A missing upstream key is a warning, not a crash.** The admin API and the test suite don't
    need the upstream. Chat requests are then expected to fail with an upstream 401, which is not retried.
11. **The catalog is validated against the registry at startup.** A typo in a provider name in
    `catalog.yaml` stops the app from starting, instead of failing on the first request.

## Open points / follow-ups

- **Invalid JSON on a 2xx response.** `chat` raises a plain `ValueError` rather than a
  `ProviderError` if the upstream returns 2xx with a body that isn't JSON. Decide whether to map
  it, and whether it should be retryable.
- **Malformed SSE data.** A `ValueError` from the parser in the middle of a stream is not mapped
  to `ProviderError` yet. Handling it belongs to mid-stream error handling in the chat endpoint.
- **No startup tests.** The catalog-vs-registry check and the missing-key warning in `lifespan`
  are not covered by tests yet.
- **Only one provider.** `build_registry` registers KodikRouter only. Adding another
  OpenAI-compatible upstream would need provider settings beyond the current two fields.

## Next steps

- `POST /v1/chat/completions` with gateway-side fallback over the alias's deployments, retries
  on retryable `ProviderError`, and the `X-Gateway-Deployment` header.
- Streaming responses: retry only before the first chunk is sent, then handle errors in the
  middle of the stream.
- Record usage per request (deployment, tokens, cost) using `cost_for_deployment`.
