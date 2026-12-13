# test: add openai SDK acceptance tests

## Commit message

```
test: add openai SDK acceptance tests

- the official openai SDK (AsyncOpenAI) runs against the app in-process over an
  ASGI transport with retries disabled; upstream mocked with respx
- covers models list/retrieve, typed non-streaming completions, streaming with
  and without include_usage, transparent fallback, and X-Gateway-* headers
- gateway errors surface as the right SDK exceptions (upstream 401 → 502, never
  AuthenticationError)
- make sdk-smoke runs a short live subset against a running gateway
- README usage examples: curl, curl streaming, and the openai SDK
```

## Summary

The brief requires `POST /v1/chat/completions` to work with the official `openai` SDK when only
`base_url` and `api_key` change. Until now the tests sent raw HTTP. This commit drives the gateway
through the SDK itself. No application code changed.

There are five parts:

- **Fixtures.** An `AsyncOpenAI` client that calls the app in-process.
- **Acceptance tests.** 27 tests for models, chat, streaming and errors.
- **Live check.** `make sdk-smoke` against a running gateway.
- **README.** Usage examples and one known limitation.
- **Dependency.** `openai` 3.68.0, for development only.

Checks run before committing:

- `make test`: 442 passed. That is the 415 existing tests plus 27 new ones.
- `make lint`: clean (ruff, `mypy app` strict on 54 source files, frontend eslint).
- `ruff format --check .` in `backend/`: clean.
- `uv run mypy --strict tests`: **2 errors**, both there before this commit
  (`test_admin_requests.py:212` and `test_provider_registry.py:43`).

Also checked by hand:

- Gateway behaviour was broken on purpose, one change at a time, to see the non-streaming and
  streaming tests fail: an extra parameter forwarded, `max_tokens` dropped, the attempts header
  dropped, 503 not retried, the first chunk lost, `[DONE]` omitted, and usage always or never
  sent. The error-mapping tests were not checked this way.
- `scripts.sdk_smoke` against a temporary gateway with a fake upstream and the test database:
  4 checks passed with a valid key and failed with a wrong one.
- `make sdk-smoke` was **not** run against real KodikRouter.

## Structure

```
llm-gateway/
├── Makefile                       # changed: sdk-smoke target
├── README.md                      # changed: usage examples, known limitations
└── backend/
    ├── pyproject.toml             # changed: openai dev dependency
    ├── uv.lock                    # changed
    ├── scripts/
    │   └── sdk_smoke.py           # new: live SDK check
    └── tests/
        ├── conftest.py            # changed: api_key and sdk fixtures
        ├── upstream.py            # changed: ok_response accepts content=None
        └── test_openai_sdk.py     # new: 27 tests
```

There is no migration.

## Changes by area

### Fixtures (`tests/conftest.py`)

- `api_key` returns the plain text of a new key. Modules with their own `api_key` fixture still
  use theirs.
- `sdk` builds `AsyncOpenAI` over `httpx.ASGITransport` and closes the HTTP client after the test.
- `max_retries=0`: the SDK retries 429 and 5xx itself, which would hide what the gateway
  returned.

respx patches the network transports only, so it mocks the upstream without intercepting the
SDK's in-process calls.

### Acceptance tests (`tests/test_openai_sdk.py`)

| Area | What's checked |
| ---- | -------------- |
| Models | List and retrieve return `Model` objects; an unknown id raises `NotFoundError` |
| Chat | Typed `ChatCompletion` with alias, content and usage; `temperature`, `max_tokens` and the upstream model id are sent |
| Headers | `X-Gateway-Deployment`, `X-Gateway-Attempts` and `X-Request-Id` through `with_raw_response` |
| Fallback | A 503 on the primary is served by the secondary, with and without streaming |
| Compatibility | `top_p` and `user` are accepted and not forwarded; `content: null` gives `None` |
| Streaming | Alias on every chunk, first token kept, `[DONE]` sent, usage once when requested and absent otherwise |
| Mid-stream error | Content so far is delivered and the stream ends without an exception |
| Fault injection | An injected 503 on the primary is served by the secondary |

Errors map to these SDK exceptions:

| Cause | Exception | Status | `code` |
| ----- | --------- | ------ | ------ |
| Wrong or revoked key | `AuthenticationError` | 401 | `invalid_api_key` |
| Unknown model | `NotFoundError` | 404 | `model_not_found` |
| Empty `messages`, `temperature` 3 | `BadRequestError` | 400 | none (`param` is set) |
| Upstream 400 | `BadRequestError` | 400 | none |
| Upstream 401 | `InternalServerError` | 502 | `upstream_auth_error` |
| Upstream 402 | `InternalServerError` | 502 | `upstream_insufficient_credits` |
| Every deployment 429 | `RateLimitError` | 429 | none |
| Every deployment 503 (streaming) | `InternalServerError` | 503 | `upstream_unavailable` |
| Every deployment times out | `InternalServerError` | 504 | `upstream_timeout` |

In the upstream 400 message, the upstream model id is replaced by the alias.

### Live check (`scripts/sdk_smoke.py`, `make sdk-smoke`)

It uses the sync `OpenAI` client with default settings and reads `GATEWAY_URL` (default
`http://localhost:8000/v1`) and `GATEWAY_KEY`. It runs four checks: `models.list`, a
non-streaming `fast-chat` call, a streaming one with `include_usage`, and an unknown model
expecting `NotFoundError`. Each prints a `PASS` or `FAIL` line, and any failure exits non-zero.

Run `source scripts/dev-env.sh` first, or pass `KEY=...`. The calls are billed, and `make test`
never runs it.

### README

`Usage examples` has a curl call, a streaming curl call, an SDK snippet for both, and how to run
the live check. `Known limitations` notes that SDK retries stack on gateway fallback.

## Decisions and reasoning

1. **Test through the SDK in-process.** It exercises the SDK's parsing and exception classes
   without a server or a real upstream.
2. **Re-validate the completion.** The SDK builds responses leniently, so the test also runs
   `ChatCompletion.model_validate`.
3. **Check `[DONE]` on raw lines.** The SDK ends iteration quietly when it is missing.
4. **Upstream 401 and 402 are 502.** They describe the gateway's account, not the client's key.
5. **Record current mid-stream behaviour.** The test name carries `commit16_policy`, so it is
   easy to find when the policy changes.
6. **Keep the live check out of `make test`.** It needs a running gateway and costs money.

## Open points / follow-ups

- **The live check is narrower than the tests.** It has no retrieve, fallback, header or
  error-mapping checks beyond the unknown model.
- **The default SDK transport is not covered by the tests.** `openai` 3.x is built on
  `httpx2` and still accepts `httpx.AsyncClient`. The fixture relies on that, with a
  `type: ignore` because the SDK's type hint names only `httpx2`.
- **A mid-stream error is nearly silent.** The only sign is that no chunk has a `finish_reason`.
- **`finish_reason` can arrive twice.** The upstream usage chunk repeats the finish choice and
  the gateway passes it on.
- **An exhausted 429 has no `code`.**
- **The README model table is out of date.** It lists `fast-chat` as Qwen first, while the
  catalog starts with Google. It was like that before.

## Next steps

- Run `make sdk-smoke` against real KodikRouter.
- Fix the `mypy --strict tests` errors.
- Refine the mid-stream error policy.
- Update the `fast-chat` row in the README model table.
