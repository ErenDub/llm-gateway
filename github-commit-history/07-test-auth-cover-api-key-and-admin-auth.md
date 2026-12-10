# test(auth): cover API key and admin auth

## Commit message

```
test(auth): cover API key and admin auth

- test database (gateway_test) created on demand; schema built once per session
- per-test transaction rollback with savepoints, app/client/key factory fixtures
- tests for admin key endpoints (show-once secret, list, idempotent revoke, validation)
- tests for bearer auth (missing, malformed, unknown, revoked, valid, last_used throttle)
- make test starts Postgres automatically
```

## Summary

This commit adds the database test setup and uses it to cover the two auth features that had no
tests yet: the admin key endpoints and the `require_api_key` dependency. Tests run against a
separate `gateway_test` database. The fixtures create it if it is missing and build the schema
once per session. Each test runs inside one outer transaction that is rolled back afterwards, so
tests never see each other's data.

`make test` now starts the `db` container itself, so the whole suite runs with one command. No
application code changed.

Checks run before committing:

- `make test` (starts `db`, then `uv run pytest`): 54 passed. That is the 27 existing tests plus
  17 admin key tests and 10 bearer auth tests.
- `uv run ruff check .` and `ruff format --check tests`: clean.
- `uv run mypy app`: strict, clean (19 source files).
- `uv run mypy --strict tests`: clean (9 source files).

## Structure

```
llm-gateway/
├── .env.example                   # + TEST_DATABASE_URL (used only by tests)
├── Makefile                       # test: docker compose up -d --wait db, then pytest
├── README.md                      # Tests section: Postgres starts automatically, gateway_test
└── backend/
    ├── pyproject.toml             # pytest-asyncio: session-scoped event loop
    └── tests/
        ├── conftest.py            # new: DB, app, client, admin and key factory fixtures
        ├── helpers.py             # new: assert_openai_error, CreateApiKey protocol
        ├── test_admin_keys.py     # new
        ├── test_api_key_auth.py   # new
        ├── test_errors.py         # uses the shared app/client and helpers
        └── test_deps_admin.py     # uses the shared app/client/admin_headers
```

## Changes by area

### Configuration

- `.env.example` gains `TEST_DATABASE_URL=postgresql+asyncpg://gateway:gateway@localhost:5432/gateway_test`,
  with a comment that only tests use it.
- `pyproject.toml` sets two pytest-asyncio 1.5 options to `"session"`:
  `asyncio_default_fixture_loop_scope` and `asyncio_default_test_loop_scope`. Session-scoped
  async fixtures, such as the engine, and all tests share one event loop. The option names were
  checked against the installed plugin.

### Fixtures (`tests/conftest.py`)

| Fixture | Scope | Behaviour |
| ------- | ----- | --------- |
| `test_settings` | session | `Settings` with `admin_token="test-admin-token"`, `key_pepper="test-pepper"`, `database_url` from `TEST_DATABASE_URL` or the localhost `gateway_test` default |
| `engine` | session | Connects to the `postgres` database with AUTOCOMMIT and runs `CREATE DATABASE` if `gateway_test` is missing. Then creates a `NullPool` engine, runs `drop_all` + `create_all`, yields, and disposes it. |
| `db_session` | function | Opens a connection and an outer transaction, yields an `AsyncSession` with `join_transaction_mode="create_savepoint"` and `expire_on_commit=False`, then closes it and rolls back. |
| `app` | function | `create_app()` with `get_session` overridden to return `db_session` and `get_settings` to return `test_settings` |
| `client` | function | `AsyncClient` with `ASGITransport(app=app, raise_app_exceptions=False)` and base URL `http://test` |
| `admin_headers` | function | `{"Authorization": "Bearer test-admin-token"}` |
| `create_api_key` | function | Async factory `(name="test-key") -> (ApiKey, plain_key)` that calls `services.api_keys.create_key` with `db_session` and the test pepper |

The admin token and pepper are module constants used by both `test_settings` and
`admin_headers`, so they can't drift apart.

### Helpers (`tests/helpers.py`)

- `assert_openai_error(resp, status, error_type)` moved here from `test_errors.py`. It checks
  the status, the `{"error": {message, type, param, code}}` shape, a non-empty message and the
  type, and returns the error object.
- `CreateApiKey` is a `Protocol` describing the factory fixture, so tests can annotate it under
  `mypy --strict`.

### Existing tests

- `test_errors.py` overrides `app` to add its test-only error routes and uses the shared
  `client`. Its own client fixture and copy of `assert_openai_error` are removed.
- `test_deps_admin.py` overrides `app` to add `GET /_test/admin`, and uses `client` and
  `admin_headers`. `_make_client` is gone. `unconfigured_client` reuses the shared client and
  swaps in settings with an empty `admin_token`.

### Admin key endpoints (`tests/test_admin_keys.py`, 17 tests)

| Area | What is checked |
| ---- | --------------- |
| Create | 201; `key` starts with `gw_`; `prefix == key[:12]`; `Cache-Control: no-store`; no `key_hash` in the body |
| Storage | The DB row holds `hash_key(plain, pepper)`, and the plain key is in no column |
| List | Newest first; no `key` or `key_hash` in any item; `active` / `revoked` status is correct |
| Revoke | Status `revoked`, `revoked_at` set, no secret fields; a second DELETE returns 200 with the same `revoked_at`; unknown UUID gives 404; `not-a-uuid` gives 400 |
| Validation | Empty, whitespace-only and 101-character names give 400 with `param == "name"` |
| Auth | Create, list and revoke each return 401 with no token and with a wrong token |

### Bearer auth (`tests/test_api_key_auth.py`, 10 tests)

A local `app` override adds `GET /_test/protected`, which depends on `require_api_key` and
returns the key's `id` and `name`.

| Case | Expected |
| ---- | -------- |
| No `Authorization` header | 401, code `invalid_api_key` |
| `Basic xyz` | 401 |
| `Bearer abc`, `Bearer sk-…` | 401 "Incorrect API key provided." |
| Well-formed unknown `gw_` key | 401 "Incorrect API key provided." |
| Revoked key | 401 with a body identical to the unknown-key response |
| Valid key | 200 with the right `id` and `name` |
| `last_used_at` NULL | Set after the request |
| `last_used_at` 10 s ago | Unchanged (throttled) |
| `last_used_at` 2 min ago | Updated |

The throttle cases set `last_used_at` directly through `db_session` and read it back with a
column `SELECT`, which bypasses the identity map.

### Makefile and README

- `make test` runs `docker compose up -d --wait db` and then `cd backend && uv run pytest`. The
  `db` service has a healthcheck, so `--wait` blocks until Postgres accepts connections. If the
  container fails to start, `make` stops before pytest.
- The README Tests section says that `make test` starts Postgres automatically, that tests use
  a separate `gateway_test` database, and that they never call the real API.

## Decisions and reasoning

1. **Rollback per test instead of truncating tables.** Rolling back the outer transaction is
   fast and leaves no data behind. With `create_savepoint`, code under test can call `commit()`
   normally: the session only releases a savepoint, and the outer transaction stays open.
2. **Schema from `Base.metadata`, not Alembic.** `drop_all` + `create_all` once per session is
   quick and always matches the models. Alembic migrations are checked separately by `make up`.
3. **`NullPool` for the test engine.** Each test gets a fresh connection, so no pooled
   connection is reused after its transaction was rolled back.
4. **Create the test database on demand.** A fresh checkout only needs `make test`. Nobody has
   to create `gateway_test` by hand or touch the dev database.
5. **`expire_on_commit=False` in `db_session`.** This mirrors the app's `SessionLocal`.
   `require_api_key` commits the `last_used_at` update and then reads `api_key.id` and
   `api_key.name`. With the SQLAlchemy default, that read tried a lazy reload after the commit,
   which async sessions can't do, and the request returned 500. The app was fine in production,
   so the fixture was changed and app code was left alone.
6. **Times relative to Postgres `now()`.** `now()` returns the start time of the transaction,
   and each test runs in one transaction. The throttle tests compute "10 s ago" and "2 min ago"
   from that value, and the list-ordering test sets distinct `created_at` values directly,
   because every row created inside one test would otherwise share the same timestamp.
7. **Overriding `app` per test module.** Modules that need a test-only route override `app` and
   request the shared one. The shared `client` then picks up the extra route, and there is no
   second app or client setup.
8. **Revoked and unknown keys compared on the full body.** Checking only the status code could
   miss a leak in the message or the code. Comparing the whole JSON proves the two cases can't
   be told apart.

## Open points / follow-ups

- **All HTTP tests now need Postgres.** `app` depends on `db_session`, so `test_errors.py` and
  `test_deps_admin.py` no longer run without a database. `make test` starts it automatically.
- **`TEST_DATABASE_URL` is read only from the process environment.** A value set only in `.env`
  is ignored and the default URL is used.
- **`require_api_key` depends on `expire_on_commit=False`.** A session built elsewhere without
  that option would break the same read. Copying `id` and `name` into locals before the commit
  would remove the dependency.
- **Keys created in one transaction share `created_at`.** `GET /admin/keys` orders only by
  `created_at`. Adding `id` as a secondary sort key would make the order fully deterministic.
- **Still open from earlier commits:** an empty `KEY_PEPPER` gives a 500 on create and auth, and
  the `ApiKey` docstring still says "SHA-256 hash" instead of HMAC-SHA256.

## Next steps

- Provider interface and KodikRouter client (httpx, async).
- `POST /v1/chat/completions` protected by `require_api_key`.
