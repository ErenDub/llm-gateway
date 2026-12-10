# feat(api): return errors in OpenAI error format

## Commit message

```
feat(api): return errors in OpenAI error format

- ErrorResponse schema and GatewayError with typed factory helpers
- handlers for GatewayError, HTTP errors (incl. routing 404/405),
  validation errors (400) and unhandled exceptions (500, no leak)
- tests covering status codes and body shape for every error path
```

## Summary

This commit makes every error the gateway returns look like an OpenAI API error:
`{"error": {"message", "type", "param", "code"}}`. This shape is what the official `openai` SDK
parses into its exception classes, so clients see a normal `openai.NotFoundError` or
`openai.BadRequestError` instead of a FastAPI `{"detail": ...}` body. It adds the response schema,
a `GatewayError` exception with factory functions for every status the gateway uses, and
exception handlers for gateway errors, HTTP errors (including FastAPI's own routing 404/405),
request validation errors and unexpected exceptions. No endpoint raises these errors yet, apart
from the test routes.

Checks run before committing:

- `uv run pytest`: 8 passed (7 new error tests + `/healthz`).
- `uv run ruff check .` and `ruff format --check .`: clean.
- `uv run mypy app tests`: strict, clean (14 source files).
- A separate manual check with a throwaway app confirmed that the `Allow: GET` header on 405 and a
  `Retry-After` header passed to `rate_limited()` both reach the client.

## Structure

```
llm-gateway/
└── backend/
    ├── app/
    │   ├── main.py                # + register_exception_handlers(app) in create_app()
    │   ├── schemas/
    │   │   ├── __init__.py        # new (empty)
    │   │   └── errors.py          # new: ErrorDetail, ErrorResponse
    │   └── api/
    │       ├── __init__.py        # new (empty)
    │       └── errors.py          # new: GatewayError, factories, handlers, registration
    └── tests/
        └── test_errors.py         # new: one test per error path
```

## Changes by area

### Schemas (`app/schemas/errors.py`)

| Model | Fields |
| ----- | ------ |
| `ErrorDetail` | `message: str`, `type: str`, `param: str \| None = None`, `code: str \| None = None` |
| `ErrorResponse` | `error: ErrorDetail` |

`param` and `code` are always present in the JSON, as `null` when unset, the same way the OpenAI
API returns them.

### `GatewayError` and factories (`app/api/errors.py`)

`GatewayError(Exception)` stores `status_code`, `message`, `type`, `param`, `code` and an optional
`headers` dict. `to_response()` builds a `JSONResponse` from `ErrorResponse` with those headers.

| Factory | Status | `type` | `code` | Notes |
| ------- | ------ | ------ | ------ | ----- |
| `invalid_request(message, param=None, code=None)` | 400 | `invalid_request_error` | caller's | |
| `authentication_error()` | 401 | `invalid_request_error` | `invalid_api_key` | |
| `permission_denied()` | 403 | `permission_error` | `permission_denied` | |
| `not_found()` | 404 | `invalid_request_error` | `not_found` | |
| `model_not_found(model)` | 404 | `invalid_request_error` | `model_not_found` | `param="model"`, names the model in the message |
| `rate_limited(headers=None)` | 429 | `rate_limit_error` | `rate_limit_exceeded` | headers for `Retry-After` |
| `upstream_error()` | 502 | `server_error` | `upstream_error` | |
| `service_unavailable()` | 503 | `server_error` | `service_unavailable` | |
| `gateway_timeout()` | 504 | `server_error` | `gateway_timeout` | |

Every factory except `invalid_request` and `model_not_found` has a default message.

### Handlers

`register_exception_handlers(app)` registers four handlers. `create_app()` calls it right after
adding the CORS middleware.

| Exception | Response |
| --------- | -------- |
| `GatewayError` | Its own status, body and headers. |
| `starlette.exceptions.HTTPException` | Same status, `message = str(detail)`, `type` is `server_error` for 5xx and `invalid_request_error` otherwise, `exc.headers` kept. |
| `RequestValidationError` | 400 `invalid_request_error`. Message `"<path>: <msg>"` from the first error; `param` is the dotted path without the leading `body` (for example `messages.0.content`); `code` is `null`. Malformed JSON gives `"Invalid JSON body: JSON decode error"` with `param: null`. A missing body gives `"Field required"` with `param: null`. |
| `Exception` | 500 `server_error`, message `"Internal server error"`. Logged with `logger.exception` together with the method and path. |

### Tests (`tests/test_errors.py`)

- The fixture builds the real app with `create_app()` and adds four temporary routes:
  - `/test/model-not-found` raises `model_not_found("foo")`
  - `/test/forbidden` raises FastAPI's `HTTPException(403)`
  - `/test/boom` raises `RuntimeError`
  - `POST /test/items` takes a `name: str, count: int` body
- The client is `httpx.AsyncClient` with `ASGITransport(app=app, raise_app_exceptions=False)`, so
  the 500 case comes back as a response.
- `assert_openai_error(resp, status, error_type)` checks:
  - the status code
  - that the top-level keys are exactly `{"error"}`
  - that the `error` keys are exactly `message`, `type`, `param` and `code`
  - that the message is a non-empty string, and the `type`

  It returns the `error` dict for further checks.
- What each test checks on top of the helper:

  | Test | Checks |
  | ---- | ------ |
  | GatewayError | 404, `code: model_not_found`, `param: model` |
  | HTTPException | 403, message `Forbidden` |
  | Unknown route | 404 |
  | Wrong method | 405 (`DELETE /healthz`) |
  | Invalid field | 400, `param: count`, `code: null`, message starting `count: ` |
  | Malformed JSON | 400 |
  | Unhandled exception | 500, message `Internal server error`; neither the exception text nor `Traceback` appears in the body |

## Decisions and reasoning

1. **Starlette's `HTTPException`, not FastAPI's.** FastAPI's `HTTPException` is a subclass of
   Starlette's. The router raises Starlette's version for unknown paths (404) and wrong methods
   (405). Registering the handler on the base class catches both kinds.
2. **400 instead of FastAPI's default 422 for validation errors.** The OpenAI API returns 400 for
   bad requests, and the SDK maps 400 to `BadRequestError`. A 422 would surface as a generic
   `UnprocessableEntityError`.
3. **Only the first validation error is reported.** OpenAI errors carry one `message` and one
   `param`. The first error is enough to fix the request, and the message stays readable.
4. **Malformed JSON handled separately.** For a JSON decode error, the location is a character
   offset rather than a field, so showing it as `param` would be misleading. The message says the
   JSON is invalid instead.
5. **No details leak from the 500 handler.** The exception text and stack trace go only to the
   log. Exception messages can contain upstream responses, SQL or configuration values, so the
   client always gets the same generic message.
6. **Headers carried on the exception.** `GatewayError.headers` and `HTTPException.headers` are
   passed through. This keeps `Allow` on 405, and lets later code send `Retry-After` on 429 and
   `X-Gateway-Deployment` on upstream errors.
7. **Handlers take `Exception` and narrow it with `isinstance`.** Starlette types exception
   handlers as `(Request, Exception) -> Response`. A handler declared with a narrower parameter
   type fails mypy strict, so each handler accepts `Exception` and narrows it.
8. **Defaults for `code` and `type` where the brief left them open.** `permission_denied` uses
   `permission_error` / `permission_denied`. The 404, 429 and 5xx factories set short `code`
   values so clients can branch on them without parsing the message.
9. **Test routes added in the fixture, not in the app.** The production app has no test-only
   routes. Each test still runs through the real `create_app()`, so the CORS middleware and
   handler registration are exercised exactly as in production.

## Open points / follow-ups

- **500 responses have no CORS headers.** Starlette sends the response from the `Exception`
  handler in `ServerErrorMiddleware`, which sits outside `CORSMiddleware`. A browser on another
  origin, such as the console, sees a CORS failure instead of the JSON body. All other statuses
  are unaffected. Fixing this needs CORS headers added to the 500 response or a different
  middleware order.
- **Generic message for `HTTPException` with no detail.** Starlette fills in the standard reason
  phrase (`Not Found`, `Method Not Allowed`), which is fine but not as specific as OpenAI's
  messages, for example "Unknown request URL: GET /x".
- **Non-string `detail`.** `str(detail)` is used, so a dict or list detail would be shown as its
  Python representation. Nothing raises that today.
- **Validation errors outside the body.** Only the leading `body` is stripped from the path, so a
  query or header error would show a `param` such as `query.limit`. Nothing has query parameters
  yet.
- **Streaming errors.** These handlers only cover errors raised before a response starts. Errors
  in the middle of an SSE stream need to be sent as an error event, which comes with the
  chat completions endpoint.

## Next steps

- Hashed API key creation and Bearer auth (`security/`, `api/deps.py`), raising
  `authentication_error()` for missing, invalid or revoked keys.
- Provider interface and KodikRouter client (httpx, async), mapping upstream failures to
  `upstream_error` / `service_unavailable` / `gateway_timeout`.
- OpenAI-compatible `POST /v1/chat/completions` with streaming, fallback and retry rules, using
  `model_not_found` for unknown aliases.
