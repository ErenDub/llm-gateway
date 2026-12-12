# feat(admin): add fault injection

## Commit message

```
feat(admin): add fault injection

- make a chosen deployment fail with a status code (400-599) or a timeout,
  optionally after a delay and for a limited number of attempts
- injected faults raise real ProviderErrors in the router, so retry rules,
  fallback, error mapping and usage recording behave exactly as for real failures
- works for non-streaming and streaming requests (before the first chunk)
- admin API: list, set, remove and clear faults; FAULTS config loaded at startup
- injected attempts recorded with an 'injected:' error prefix
```

## Summary

Fallback could only be seen when the upstream actually failed. An operator can now make a chosen
deployment fail on purpose, for demos and testing, and watch the gateway react.

A fault replaces the upstream call: the router raises a `ProviderError` before the provider is
called. Everything after that point is the same code that handles a real failure.

There are five parts:

- **Injector.** `Fault` describes one failure; `FaultInjector` holds the active ones in memory.
- **Router.** It checks for a fault at the start of every attempt, streaming or not.
- **Admin API.** Four endpoints under `/admin/faults`.
- **Startup config.** The `FAULTS` setting loads faults when the app starts.
- **Tests.** 33 new tests.

Checks run before committing:

- `uv run pytest`: 365 passed. That is the 332 existing tests plus 33 new ones: 12 unit tests,
  14 admin API tests and 7 end-to-end tests.
- `make lint`: clean (ruff, `mypy app` strict on 49 source files, frontend eslint).
- `ruff format --check .`: clean.
- `uv run mypy --strict tests`: **1 error** in `test_provider_registry.py:43`
  (`list[FakeProvider]` is not accepted as `Iterable[Provider]`). It was there before, and this
  commit does not touch that file.

## Structure

```
llm-gateway/
├── .env.example                        # changed: FAULTS with a commented example
└── backend/
    ├── app/
    │   ├── api/
    │   │   ├── admin/faults.py         # new: /admin/faults endpoints
    │   │   └── deps.py                 # changed: get_faults
    │   ├── routing/
    │   │   ├── faults.py               # new: Fault, FaultInjector
    │   │   ├── router.py               # changed: fault check on every attempt
    │   │   └── __init__.py             # changed: exports
    │   ├── schemas/faults.py           # new: FaultIn, FaultOut, FaultList
    │   ├── services/faults.py          # new: parse_faults for the FAULTS setting
    │   ├── config.py                   # changed: faults setting
    │   └── main.py                     # changed: builds the injector, includes the router
    └── tests/
        ├── conftest.py                 # changed: a fresh injector per test app
        ├── test_faults.py              # new: unit tests
        ├── test_admin_faults.py        # new: API tests
        └── test_fault_injection_e2e.py # new: end-to-end tests
```

## Changes by area

### Injector (`app/routing/faults.py`)

| Field | Rule |
| ----- | ---- |
| `status_code` | 400–599; exactly one of this or `timeout` |
| `timeout` | `true` for a timeout instead of a status |
| `delay_ms` | 0–30000, waited before the error is raised |
| `times` | at least 1; `None` means until removed |

`check(deployment, request_id)` returns at once if there is no fault. Otherwise it counts the
use, waits for the delay, logs a warning and raises `ProviderError` with the message
`injected: status N` or `injected: timeout`.

### Router (`app/routing/router.py`)

`Router` takes an optional `FaultInjector`. Both `chat()` and `open_stream()` call it inside the
`try` that already handles `ProviderError`, before calling the provider:

- an injected error becomes a normal failed attempt, with the delay in its latency;
- the retry rules decide whether the next deployment is tried;
- on a streaming request no upstream stream is opened, so there is nothing to close.

### Admin API (`app/api/admin/faults.py`)

All four need the admin token.

| Endpoint | Result |
| -------- | ------ |
| `GET /admin/faults` | Active faults with `remaining_times` |
| `PUT /admin/faults/{deployment}` | Sets or replaces a fault; 404 if the deployment is not in the catalog |
| `DELETE /admin/faults/{deployment}` | 204; 404 if no fault is set |
| `DELETE /admin/faults` | 204, clears all faults |

An invalid body returns 400, with `param` naming the field. If both or neither of `status_code`
and `timeout` are given, `param` is `status_code`.

### Startup config (`app/services/faults.py`, `app/main.py`)

`FAULTS` is a JSON object mapping a deployment name to a fault:

```
FAULTS={"fast-chat.gemma": {"status_code": 503}}
```

Bad JSON, an invalid fault, a misspelled field or an unknown deployment stops startup with a
message that begins `invalid FAULTS:`. Each loaded fault is logged as
`FAULT INJECTION ACTIVE` at WARNING level.

### Tests

| File | What's checked |
| ---- | -------------- |
| `test_faults.py` | Validation, retryable and non-retryable errors, `times`, the delay |
| `test_admin_faults.py` | 401 on all four endpoints, 404s, 400 `param` names, set/list/delete/clear |
| `test_fault_injection_e2e.py` | 503 and timeout fall back, 400 does not, streaming, `times=1`, `FAULTS` at startup |

In the end-to-end tests the faulted deployment is checked to have received no upstream call.
With the router's fault check disabled, 6 of the 7 failed; the other one only checks that
startup rejects an unknown deployment.

`conftest.py` also sets `faults=""` in `test_settings`, so a `FAULTS` value in `.env` does not
leak into tests that use those settings.

## Decisions and reasoning

1. **Inject at the router, not in the provider.** It is one place for both request types, and
   the provider client stays free of test code.
2. **Raise a real `ProviderError`.** Retry rules, fallback, error mapping and recording need no
   fault-specific branches.
3. **Count a use before the delay.** Otherwise concurrent requests arriving during the delay
   could all fire a `times=1` fault.
4. **`FAULTS` rejects unknown fields.** `"time": 1` would silently create a permanent fault.
5. **In memory.** Faults are a demo tool, so there is no table and no migration.

## Open points / follow-ups

- **The recorded error does not start with `injected:`.** The recorder puts the error kind in
  front of every attempt error, so the column reads `http: injected: status 503` or
  `timeout: injected: timeout`. This differs from the last line of the commit message.
- **`PUT` ignores unknown fields.** Unlike `FAULTS`, a misspelled `times` creates a fault that
  stays until removed.
- **One process only.** Faults are not shared between workers. The container currently starts a
  single uvicorn process.
- **Restarts reload `FAULTS`.** A fault removed through the API comes back, with `times` reset.
- **No environment guard.** The endpoints exist in every deployment; anyone with the admin token
  can make requests fail.
- **Not in the README.** `FAULTS` is documented only in `.env.example`.
- **Only before the first chunk.** A failure in the middle of a stream cannot be injected.

## Next steps

- Decide whether `PUT` should reject unknown fields.
- Decide whether fault injection needs a setting that turns it off.
- Document fault injection in the README.
