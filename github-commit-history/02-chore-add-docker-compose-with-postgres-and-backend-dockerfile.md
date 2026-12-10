# chore: add docker compose with postgres and backend Dockerfile

## Commit message

```
chore: add docker compose with postgres and backend Dockerfile

- backend: multi-stage-friendly Dockerfile with uv, non-root user, layer caching
- compose: postgres 16 with healthcheck and named volume, backend depends on healthy db
- make: up, down, logs, ps, db-shell targets; README docker quick start
```

## Summary

This commit makes the project runnable with Docker. It adds a container image for the backend,
a compose file that starts Postgres 16 next to the backend, Makefile shortcuts for the common
compose commands, and a "Run with Docker" section in the README. The application code did not
change.

Checks run before committing:

- `docker build ./backend`: image builds. The first attempt timed out pulling from `ghcr.io`; a
  retry worked.
- Container smoke test: `GET /healthz` returned `200 {"status":"ok"}`, and the process ran as
  `uid=10001(app)`.
- `docker compose config`: the file is valid, and the backend's `DATABASE_URL` resolves to
  `db:5432/gateway`.
- `make -n up down logs ps db-shell`: every target prints the expected command.
- `uv run pytest`, `ruff check .`, `mypy app`: 1 passed, clean, clean.
- A full `make up` with both containers was **not** run.

## Structure

```
llm-gateway/
├── docker-compose.yml         # new: db (postgres:16) + backend services, pgdata volume
├── Makefile                   # + up, down, logs, ps, db-shell
├── README.md                  # + "Run with Docker" under Quick start
└── backend/
    ├── Dockerfile             # new: python:3.12-slim + uv, non-root, port 8000
    └── .dockerignore          # new: venv, caches, tests, .env files, git/OS files
```

## Changes by area

### Backend image

| File | What it does |
| ---- | ------------ |
| `backend/Dockerfile` | `python:3.12-slim` base. Copies `uv`/`uvx` from `ghcr.io/astral-sh/uv:latest`. Sets `UV_COMPILE_BYTECODE=1`, `UV_LINK_MODE=copy`, `PYTHONUNBUFFERED=1`. Copies `pyproject.toml`, `uv.lock` and `.python-version`, runs `uv sync --frozen --no-dev --no-install-project`, then copies the code with `--chown=app:app`. Puts `/app/.venv/bin` on `PATH`, runs as a system user `app` (uid 10001), exposes 8000, starts `uvicorn app.main:app --host 0.0.0.0 --port 8000`. |
| `backend/.dockerignore` | Excludes `.venv/`, `__pycache__/`, `*.py[cod]`, pytest/mypy/ruff caches, coverage output, `tests/`, `.env` and `.env.*`, `.git/`, `.DS_Store`, and the Docker files themselves. |

### Compose

| Service | Configuration |
| ------- | ------------- |
| `db` | `postgres:16`, `env_file: .env` (`POSTGRES_USER/PASSWORD/DB`), port `5432:5432`, volume `pgdata:/var/lib/postgresql/data`. Healthcheck `pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}` every 5s, 10 retries. |
| `backend` | `build: ./backend`, `env_file: .env`, `DATABASE_URL=postgresql+asyncpg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@db:5432/${POSTGRES_DB}`, port `8000:8000`, `depends_on: db` with `condition: service_healthy`, `restart: unless-stopped`. |

The top-level `volumes:` block declares `pgdata`. The file has no `version:` key, since Compose v2
no longer uses it.

### Makefile and README

- New targets, tab-indented and added to `.PHONY`:
  - `up`: `docker compose up --build -d`
  - `down`: `docker compose down`
  - `logs`: `docker compose logs -f backend`
  - `ps`: `docker compose ps`
  - `db-shell`: `docker compose exec db psql -U gateway -d gateway`
- The existing targets (`install`, `dev-backend`, `dev-frontend`, `test`, `lint`) are unchanged.
- README "Run with Docker": `cp .env.example .env`, `make up`, open
  http://localhost:8000/docs, plus one line on `logs`, `ps`, `db-shell` and `down`.

## Decisions and reasoning

1. **Dependencies installed before the code is copied.** Only `pyproject.toml`, `uv.lock` and
   `.python-version` are copied before `uv sync`, so editing app code doesn't reinstall
   dependencies. That layer is rebuilt only when the lockfile changes.
2. **`--frozen --no-dev`.** The image installs exactly what `uv.lock` pins and leaves out the test
   and lint tools.
3. **`--no-install-project`, and no second sync.** The app runs as the `app` package from `/app`,
   and uvicorn adds its working directory to `sys.path`. Installing the project would build the
   unused `src/backend` package through `uv_build`, which isn't needed.
4. **`UV_COMPILE_BYTECODE=1`.** `.pyc` files are built at image build time, so startup is faster
   and nothing has to be written at runtime as the non-root user.
5. **`UV_LINK_MODE=copy`.** Avoids uv's hardlink warning when the cache and the venv are on
   different filesystems in the build.
6. **Non-root user without `chown -R /app`.** A recursive `chown` after `uv sync` would copy the
   whole venv into another layer. Instead the user is created first and only the code is copied
   with `--chown=app:app`. The venv stays owned by root; the app only needs to read it.
7. **Exec-form `CMD`.** uvicorn runs as PID 1 and receives `SIGTERM` directly, so `docker compose
   down` stops it cleanly.
8. **Tests and `.env` kept out of the image.** Tests aren't needed at runtime, and leaving out
   `.env` keeps the KodikRouter key out of image layers. Secrets reach the container only at
   runtime through `env_file`.
9. **`DATABASE_URL` overridden in compose.** `.env` points at `localhost` for local development.
   Inside the compose network Postgres is reachable as `db`, and `environment:` takes priority
   over `env_file:`. Compose fills in the `${POSTGRES_*}` values from the root `.env`.
10. **`$${...}` in the healthcheck.** The doubled `$` stops Compose from substituting the values
    when it reads the file. The container's shell expands them when the check runs, using the
    variables the db service received from `env_file`.
11. **`depends_on` with `service_healthy`.** The backend starts only after `pg_isready` passes, not
    as soon as the Postgres container exists. This matters once the app connects and runs
    migrations at startup.
12. **Named volume `pgdata`.** Data survives `make down` and rebuilds. Only `docker compose down
    -v` deletes it.

## Open points / follow-ups

- **"Multi-stage-friendly" wording:** the Dockerfile is single-stage. A builder/runtime split
  would make the final image smaller (no `uv` binary or build cache in it), but isn't needed yet.
- **`uv:latest` is not pinned:** builds can change when uv releases. Pinning a version tag (for
  example `ghcr.io/astral-sh/uv:0.x.y`) would make them reproducible.
- **Database isn't used yet:** SQLAlchemy, asyncpg and Alembic aren't dependencies yet, so the
  backend doesn't connect to `db`. Once they're added, migrations need to run in the container,
  either as a startup step or with a separate `make migrate` target.
- **`db-shell` hard-codes `gateway`:** it matches `.env.example`, but it breaks if
  `POSTGRES_USER` or `POSTGRES_DB` change.
- **Host port 5432 is published:** it clashes with a local Postgres if one is running. It's kept
  so tools on the host can connect.
- **`db` also gets the localhost `DATABASE_URL`:** `env_file: .env` loads every variable into the
  Postgres container. Postgres ignores it, so it's harmless.
- **No backend healthcheck in compose**, and **the frontend isn't containerized**. It still runs
  with `make dev-frontend`.
- **Full stack not run yet:** only the backend image on its own and the compose config were
  checked. `make up` should be tried once the database is wired in.

## Next steps

- Add SQLAlchemy 2.0 async, asyncpg and Alembic, plus the first migration.
- Run migrations in the container (startup step or `make migrate`).
- Provider interface and KodikRouter client (httpx, async).
- OpenAI-compatible `POST /v1/chat/completions` with streaming, fallback and retry rules.
