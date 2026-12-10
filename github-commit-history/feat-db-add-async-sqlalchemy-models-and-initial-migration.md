# feat(db): add async SQLAlchemy models and initial migration

## Commit message

```
feat(db): add async SQLAlchemy models and initial migration

- async engine, session factory and get_session dependency
- ApiKey, RequestLog and RequestAttempt models with Decimal cost (NUMERIC 18,8)
- Alembic async setup with naming conventions and initial schema migration
- migrations run on container start; make migrate/migration/db-reset targets
```

## Summary

This commit connects the backend to Postgres. It adds SQLAlchemy 2.0 async with asyncpg, the
first three tables (API keys, request logs, and per-request upstream attempts), Alembic set up to
read its URL from the app settings, and an initial migration. The backend container now applies
migrations before it starts uvicorn, and the Makefile has targets for applying, generating and
resetting migrations. No API endpoint uses the database yet.

Checks run before committing:

- `uv run pytest`, `ruff check .`, `mypy app`: 1 passed, clean, clean (strict, 7 source files).
- Offline DDL render of `Base.metadata` for the Postgres dialect: types, nullability, `ON DELETE`
  rules and constraint names match the spec.
- `docker build ./backend`: the image builds, runs as `app`, `scripts/start.sh` is executable, and
  `alembic.ini`, `alembic/` and the `alembic` command are present.
- `make up` (full stack): `db` is healthy, the backend runs `./scripts/start.sh`, Alembic ran on
  startup, then uvicorn started. `GET /healthz` returned `{"status":"ok"}` and the container user
  is `app`.
- `alembic current`: `8de67c6c5e3c (head)`. `\dt` shows `api_keys`, `requests`,
  `request_attempts` and `alembic_version`.
- `alembic check`: "No new upgrade operations detected", so the models and the migration match.

## Structure

```
llm-gateway/
├── Makefile                          # + migrate, migration, db-reset
├── README.md                         # + "Database & migrations" section
└── backend/
    ├── Dockerfile                    # CMD -> ./scripts/start.sh, chmod +x before USER app
    ├── pyproject.toml                # + sqlalchemy[asyncio], asyncpg, alembic; ruff excludes alembic/versions
    ├── uv.lock
    ├── alembic.ini                   # new: sqlalchemy.url left empty on purpose
    ├── alembic/
    │   ├── env.py                    # new: async env, URL from Settings, Base.metadata, compare_type
    │   ├── script.py.mako            # new (generated)
    │   ├── README                    # new (generated)
    │   └── versions/
    │       └── 8de67c6c5e3c_initial_schema.py   # new: api_keys, requests, request_attempts
    ├── scripts/
    │   └── start.sh                  # new: alembic upgrade head, then exec uvicorn
    └── app/
        ├── main.py                   # + lifespan that disposes the engine on shutdown
        └── db/
            ├── __init__.py           # new: exports Base, ApiKey, RequestLog, RequestAttempt
            ├── base.py               # new: Base with MetaData naming convention
            ├── session.py            # new: engine, SessionLocal, get_session()
            └── models.py             # new: the three ORM models
```

## Changes by area

### Engine and sessions

| File | What it does |
| ---- | ------------ |
| `app/db/base.py` | `Base(DeclarativeBase)` with `MetaData(naming_convention=...)`: `ix_%(column_0_label)s`, `uq_%(table_name)s_%(column_0_name)s`, `ck_%(table_name)s_%(constraint_name)s`, `fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s`, `pk_%(table_name)s`. |
| `app/db/session.py` | Module-level `engine = create_async_engine(settings.database_url, pool_pre_ping=True)`, `SessionLocal = async_sessionmaker(engine, expire_on_commit=False)`, and `get_session()`, an async generator dependency that yields one `AsyncSession` per request. |
| `app/main.py` | `lifespan` context manager that runs `await engine.dispose()` on shutdown, passed to `FastAPI(..., lifespan=lifespan)`. |

### Models (`app/db/models.py`)

All models use the typed `Mapped[...]` / `mapped_column` style. Primary keys are `Uuid` with a
`uuid4` default, and every `created_at` is `timestamptz` with `server_default=now()`.

| Table | Columns and constraints |
| ----- | ----------------------- |
| `api_keys` (`ApiKey`) | `name` varchar(100), `key_prefix` varchar(16), `key_hash` varchar(64) unique index `ix_api_keys_key_hash`, `last_used_at` and `revoked_at` nullable timestamptz. |
| `requests` (`RequestLog`) | `api_key_id` FK to `api_keys.id` `ON DELETE RESTRICT` (indexed), `alias` varchar(200), `final_deployment` varchar(200) null, `provider` varchar(50) null, `stream` bool, `status_code` int, `error_type` varchar(100) null, `error_message` text null, `input_tokens`/`output_tokens` int default 0, `cost` `NUMERIC(18, 8)` mapped as `Decimal` default `Decimal("0")`, `latency_ms` int, `ttft_ms` int null, `usage_estimated`/`cancelled` bool default false, `created_at` indexed. Composite indexes `ix_requests_api_key_id_created_at` and `ix_requests_alias_created_at`. |
| `request_attempts` (`RequestAttempt`) | `request_id` FK to `requests.id` `ON DELETE CASCADE` (indexed), `attempt_no` int, `deployment` varchar(200), `status_code` int null, `error` text null, `latency_ms` int. |

Relationships: `RequestLog.attempts` (ordered by `attempt_no`, `cascade="all, delete-orphan"`,
`passive_deletes=True`) and `RequestAttempt.request`, linked with `back_populates`.

### Alembic

- Created with `alembic init -t async alembic`.
- `alembic.ini`: `sqlalchemy.url =` is empty, with a comment that the URL comes from
  `Settings.database_url`.
- `alembic/env.py`:
  - sets `sqlalchemy.url` from `get_settings().database_url`, with `%` escaped as `%%`
  - imports `app.db.models` so the models are registered on `Base.metadata`
  - sets `target_metadata = Base.metadata`
  - passes `compare_type=True` in both online and offline mode
- `8de67c6c5e3c_initial_schema.py`: autogenerated, creates the three tables and their indexes, and
  drops them in reverse order on downgrade.
- `pyproject.toml`: `extend-exclude = ["alembic/versions"]` under `[tool.ruff]`, so generated
  revisions aren't linted.

### Container, Makefile and README

- `scripts/start.sh` (`#!/bin/sh`, `set -e`): `alembic upgrade head`, then
  `exec uvicorn app.main:app --host 0.0.0.0 --port 8000`. The file is executable.
- `Dockerfile`: `CMD ["./scripts/start.sh"]`. `RUN chmod +x scripts/start.sh` runs before
  `USER app`. The non-root user is unchanged. `.dockerignore` already allowed `alembic.ini`,
  `alembic/` and `scripts/`.
- New Makefile targets, tab-indented and added to `.PHONY`:
  - `migrate`: `docker compose exec backend alembic upgrade head`
  - `migration`: `cd backend && uv run alembic revision --autogenerate -m "$(m)"`
  - `db-reset`: `docker compose down -v && docker compose up -d db`
- README "Database & migrations": the URL comes from settings, migrations run on container start,
  plus what `make migrate`, `make migration m="..."` and `make db-reset` do.

## Decisions and reasoning

1. **Naming convention on `MetaData`.** Without it, Postgres picks constraint names itself and
   later autogenerated migrations can't reliably refer to them to drop or change them. With it,
   names such as `pk_requests` and `fk_requests_api_key_id_api_keys` are the same every time.
2. **`pool_pre_ping=True`.** Each connection is checked before use, so connections dropped by a
   Postgres restart are replaced instead of failing the next request.
3. **`expire_on_commit=False`.** Under async, reading an expired attribute after `commit()` would
   trigger a lazy load, which raises outside a greenlet. Keeping objects loaded means a handler
   can still return data after it commits.
4. **Engine disposed in the lifespan.** Pooled connections are closed cleanly on shutdown. The
   engine is created when `app.db.session` is imported, but it doesn't connect until first use,
   so tests without a database still pass.
5. **`Numeric(18, 8)` mapped to `Decimal`.** Follows the rule that cost is never a float. Eight
   decimal places cover per-token prices; ten integer digits leave room for large totals.
6. **`ON DELETE RESTRICT` for `requests.api_key_id`.** Usage history must not disappear with a key.
   Keys are revoked (`revoked_at`) rather than deleted.
7. **`ON DELETE CASCADE` for attempts, plus `passive_deletes=True`.** Attempts only make sense with
   their request. The ORM leaves deleting them to Postgres instead of loading them first.
8. **Composite indexes `(api_key_id, created_at)` and `(alias, created_at)`.** These match the
   usage console's main queries: usage per key and per model alias over a time range.
9. **`key_hash` as a unique index.** It's the lookup column for Bearer auth, and the uniqueness
   guarantees one key per hash. Only the SHA-256 hex (64 chars) is stored. `key_prefix` is kept so
   the console can show which key is which.
10. **Database URL only from Settings.** One source of truth for the app, Alembic and Docker. The
    compose override (`db:5432`) applies to migrations as well, and no credentials live in
    `alembic.ini`. `%` is escaped because Alembic's config uses configparser interpolation.
11. **`compare_type=True`.** Autogenerate also detects column type changes, such as a different
    `String` length or `Numeric` precision, not only added or removed columns.
12. **Migrations on container start.** `make up` always boots on the latest schema. `set -e` stops
    the container if a migration fails, and `exec` makes uvicorn PID 1 so it still receives
    `SIGTERM` directly.
13. **`make migration` runs locally, not in the container.** The new revision file is written into
    the working tree, ready to review and commit. It needs Postgres reachable at the
    `DATABASE_URL` in `.env`, which the published port `5432` provides.

## Open points / follow-ups

- **Some defaults exist only in Python.** `input_tokens`, `output_tokens`, `cost`,
  `usage_estimated` and `cancelled` have ORM defaults but no `server_default`. Raw SQL inserts
  must supply them. Adding server defaults would need a new migration.
- **Redundant index:** `ix_requests_api_key_id` is covered by the composite index that starts with
  `api_key_id`. It was kept because the spec asked for it and could be dropped later.
- **String lengths were chosen here:** `alias`, `final_deployment` and `deployment` are 200,
  `provider` 50, `error_type` 100. They may need adjusting once the deployment catalog exists.
- **Generated migration style:** `alembic/versions` is excluded from ruff, so the revision keeps
  Alembic's default formatting (`Union`, single quotes). mypy only checks `app/`, so it's not
  type-checked either.
- **Migrations on start with several replicas:** if the backend is ever scaled out, more than one
  container would run `alembic upgrade head` at once. That would need a separate migration job or
  a lock.
- **Empty `app/` folder at the repo root:** an empty, untracked directory left over from an
  earlier step. Git ignores it, and it can be deleted.
- **No database tests yet:** the current test suite doesn't open a session. Tests for repositories
  and endpoints that write to the database are still to come.

## Next steps

- Hashed API key creation and Bearer auth (`security/`, `api/deps.py`), with an admin endpoint
  that shows the plain key once.
- Provider interface and KodikRouter client (httpx, async).
- OpenAI-compatible `POST /v1/chat/completions` with streaming, fallback and retry rules, writing
  to `requests` and `request_attempts`.
- Deployment catalog (YAML, prices as strings) and Decimal cost calculation.
