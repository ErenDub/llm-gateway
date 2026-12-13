# chore: add seed script

## Commit message

```
chore: add seed script

- make setup creates .env from .env.example and generates ADMIN_TOKEN and
  KEY_PEPPER when missing; never overwrites existing values or the upstream key
- make seed creates one demo API key and prints it once with curl and SDK
  examples; idempotent, --rotate replaces it
- clear message when the database is not reachable
- warn at startup when ADMIN_TOKEN is still the example placeholder
- README quick start updated to the first-run flow
```

## Summary

A first run needed hand-edited secrets and an API key created through the admin API. Two `make`
targets now do both: `make setup` prepares `.env`, and `make seed` creates a key and shows how to
use it.

There are five parts:

- **Setup script.** Creates `.env` and fills in the two local secrets.
- **Seed service and script.** Creates or rotates the `demo` key.
- **Startup warning.** For a placeholder admin token.
- **README.** The quick start follows the new flow.
- **Tests.** 21 new tests.

Checks run before committing:

- `uv run pytest`: 415 passed. That is the 394 existing tests plus 21 new ones: 12 for setup,
  8 for seeding and 1 for the warning.
- `make lint`: clean (ruff, `mypy app` strict on 54 source files, frontend eslint).
- `ruff format --check .` in `backend/`: clean.
- `uv run mypy --strict tests`: **2 errors**, both there before this commit
  (`test_admin_requests.py:212` and `test_provider_registry.py:43`).

Also checked by hand:

- `init_env.py` with the system Python 3.9.6, twice on a throwaway copy, from another directory.
  The first run generated both secrets and the second kept them.
- A temporary Docker image against a temporary database: `start.sh` applied the migrations and
  started the server, and seeding worked on the first run, the second run and with `--rotate`.

## Structure

```
llm-gateway/
├── Makefile                       # changed: setup and seed targets
├── README.md                      # changed: Quick start
├── scripts/
│   └── init_env.py                # new: creates .env, generates secrets
└── backend/
    ├── app/
    │   ├── services/seed.py       # new: seed_demo_key, SeedResult
    │   └── main.py                # changed: placeholder token warning
    ├── scripts/
    │   ├── __init__.py            # new: makes scripts a package
    │   └── seed.py                # new: python -m scripts.seed
    └── tests/
        ├── test_init_env.py       # new: 12 tests
        ├── test_seed.py           # new: 8 tests
        └── test_startup.py        # changed: 1 test
```

There is no migration.

## Changes by area

### Setup (`scripts/init_env.py`, `make setup`)

It uses only the standard library, because it runs before anything is installed.

- Copies `.env.example` to `.env` if there is no `.env`.
- Generates `ADMIN_TOKEN` and `KEY_PEPPER` with `secrets.token_urlsafe(32)` when the value is
  missing, empty, blank or `change-me`, quoted or not. Other values are kept.
- Leaves every other line as it was, including inline comments and line endings.
- Writes the file only when something changed.
- Prints `generated` or `kept` for each secret, the admin token, a reminder if
  `KODIKROUTER_API_KEY` is empty, and a reminder to restart a running backend.

### Seeding (`app/services/seed.py`, `backend/scripts/seed.py`, `make seed`)

| Situation | Result |
| --------- | ------ |
| No active `demo` key | Creates one |
| Active `demo` key, no `--rotate` | Creates nothing; says the plain key is shown only at creation |
| `--rotate` | Revokes all active `demo` keys, then creates one |

The service uses the existing `create_key` and `revoke_key`, and rejects an empty pepper before
revoking anything.

The script prints the plain key with a curl example and a five-line `openai` SDK snippet, both for
`fast-chat` and with the key filled in. It never prints the admin token, only where to find it.

It exits with code 1 and a one-line message when the database is unreachable or rejects the login,
or when `KEY_PEPPER` is empty.

`make seed` runs inside the backend container; pass `ARGS=--rotate` to replace the key.

### Startup warning (`app/main.py`)

If `ADMIN_TOKEN` is `change-me`, the lifespan logs a warning that suggests `make setup`. The app
still starts.

### README

The quick start is now `make setup`, set `KODIKROUTER_API_KEY`, `make up`, `make seed`, then try
the printed examples. A second part covers running locally, including
`alembic upgrade head`, which `make dev-backend` does not run.

### Tests

| File | What's checked |
| ---- | -------------- |
| `test_init_env.py` | New `.env`, weak and missing values, kept values, untouched lines, second run, output |
| `test_seed.py` | Create, second run, rotate, a revoked key, empty pepper, script output and database error |
| `test_startup.py` | The `change-me` warning |

The seeding tests check the keys against `/v1/models`: a new key gets 200 and a rotated one 401.
The script tests replace the service and the engine, so they do not touch a database.

## Decisions and reasoning

1. **Treat `change-me` as unset.** It is the example's placeholder, not a secret anyone chose.
2. **Standard library and Python 3.9.** `python3` on a fresh machine may be older than the
   backend needs.
3. **Seeding logic in a service.** It can be tested with the transactional test session.
4. **Do nothing on a second run.** Only hashes are stored, so an existing key cannot be shown
   again.
5. **Put the key in the examples.** They can be pasted as they are.
6. **Catch only connection errors.** Other database errors keep their traceback, so the cause is
   not hidden.

## Open points / follow-ups

- **A `change-me` pepper is replaced.** The app accepts it, so an install that already issued
  keys with `KEY_PEPPER=change-me` loses all of them after `make setup`.
- **A missing database or schema still shows a traceback.** Only unreachable servers and rejected
  logins get the short message.
- **Rotation is not atomic.** Keys are revoked and committed before the new one is created. If
  creating fails, run it again.
- **Two seeds at once can create two `demo` keys.** Names are not unique.
- **`--rotate` matches by name.** A key called `demo` made through the admin API is revoked too.
- **Setup adds only the two secrets.** An older `.env` does not get other new variables from
  `.env.example`.
- **`backend/.env` still wins.** Setup writes only the root `.env`.
- **The base URL is fixed.** The examples always use `http://localhost:8000/v1`.
- **The backend image must be rebuilt.** Run `make up` before `make seed` on an existing stack.
- **The README model table is out of date.** It lists `fast-chat` as Qwen first, while the catalog
  starts with Google. It was like that before.

## Next steps

- Update the `fast-chat` row in the README model table.
- Decide whether `make setup` should keep a `change-me` pepper when keys already exist.
- Fix the two `mypy --strict tests` errors.
