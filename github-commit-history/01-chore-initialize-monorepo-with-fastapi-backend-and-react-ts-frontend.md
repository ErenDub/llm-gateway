# chore: initialize monorepo with FastAPI backend and React TS frontend

## Commit message

```
chore: initialize monorepo with FastAPI backend and React TS frontend

- backend: uv project, FastAPI app factory, pydantic-settings config, /healthz, pytest/ruff/mypy
- frontend: Vite React TypeScript scaffold with template code removed, API base URL config
- root: CLAUDE.md, .gitignore, .env.example, Makefile, README skeleton
```

## Summary

This is the first commit of the LLM Gateway & Usage Console take-home task. It adds no business
logic. It sets up a monorepo with a runnable FastAPI backend and a React + TypeScript frontend,
shared configuration, quality tooling, and developer commands, so later commits can focus only on
features (provider interface, routing/fallback, billing, usage, admin API, console pages).

Everything was checked before committing:

- `make test`: 1 test passed (`tests/test_health.py`)
- `make lint`: ruff clean, mypy strict clean, eslint clean
- `npm run build`: TypeScript and Vite production build pass

## Structure

```
llm-gateway/
├── CLAUDE.md                  # project rules and hard requirements from the brief
├── README.md                  # title, description, quick start, tests, TBD sections
├── Makefile                   # install, dev-backend, dev-frontend, test, lint
├── .gitignore                 # Python + Node + env + OS/IDE ignores
├── .env.example               # all backend/infra variables, no real secrets
├── backend/
│   ├── .python-version        # 3.12
│   ├── pyproject.toml         # deps + pytest/ruff/mypy config
│   ├── uv.lock
│   ├── app/
│   │   ├── __init__.py
│   │   ├── config.py          # Settings (pydantic-settings) + cached get_settings()
│   │   └── main.py            # create_app() factory, CORS, GET /healthz
│   ├── src/backend/__init__.py  # leftover from `uv init` (see open points)
│   └── tests/
│       ├── __init__.py
│       └── test_health.py     # /healthz via httpx AsyncClient + ASGITransport
└── frontend/
    ├── .env.example           # VITE_API_BASE_URL
    ├── index.html             # title "LLM Gateway Console", no favicon link
    ├── package.json, package-lock.json, vite.config.ts, eslint.config.js, tsconfig*.json
    ├── public/                # favicon.svg, icons.svg (template leftovers, unused)
    └── src/
        ├── main.tsx
        ├── App.tsx            # placeholder page
        ├── index.css          # minimal reset
        ├── config.ts          # apiBaseUrl
        └── vite-env.d.ts      # ImportMetaEnv typing
```

## Changes by area

### Root

| File | What it does |
| ---- | ------------ |
| `CLAUDE.md` | Hard requirements from the brief (OpenAI SDK compatibility, gateway-side fallback, retry rules, Decimal cost, hashed keys, OpenAI error format) plus stack, layout and working rules. |
| `.gitignore` | Ignores `.env` and `.env.*` but keeps `.env.example`; Python (`.venv/`, `__pycache__/`, pytest/mypy/ruff caches, coverage); Node (`node_modules/`, `dist/`, `*.tsbuildinfo`, debug logs); `.DS_Store`, `.idea/`, `.vscode/*` except `.vscode/extensions.json`. Checked with `git check-ignore`. |
| `.env.example` | `KODIKROUTER_API_KEY` (empty), `KODIKROUTER_BASE_URL`, `ADMIN_TOKEN=change-me`, `POSTGRES_USER/PASSWORD/DB=gateway`, `DATABASE_URL` (asyncpg), `CORS_ORIGINS` as a JSON list. |
| `Makefile` | `install`, `dev-backend`, `dev-frontend`, `test`, `lint`, all `.PHONY`, tab-indented. |
| `README.md` | Description, Quick start, Tests, and TBD sections for the final write-up. |

### Backend

- **`app/config.py`**: `Settings(BaseSettings)` with `app_name`, `kodikrouter_api_key` (SecretStr),
  `kodikrouter_base_url`, `admin_token` (SecretStr), `database_url`, `cors_origins`. Reads
  `../.env` then `.env` (`extra="ignore"`). `get_settings()` is wrapped in `lru_cache`.
- **`app/main.py`**: `create_app()` builds the FastAPI app with the title from settings, adds CORS
  middleware with `expose_headers=["X-Gateway-Deployment", "X-Request-Id"]`, registers
  `GET /healthz` returning `{"status": "ok"}`, and exports `app = create_app()`.
- **`pyproject.toml`**: runtime deps `fastapi`, `httpx`, `pydantic-settings`, `uvicorn[standard]`;
  dev deps `pytest`, `pytest-asyncio`, `respx`, `ruff`, `mypy`. Tool config:
  - pytest: `asyncio_mode="auto"`, `asyncio_default_fixture_loop_scope="function"`,
    `pythonpath=["."]`, `testpaths=["tests"]`
  - ruff: `line-length=100`, `target-version="py311"`, rules `E, F, I, UP, B, ASYNC`
  - mypy: `strict=true`, `python_version="3.11"`, `plugins=["pydantic.mypy"]`
- **`tests/test_health.py`**: async test that calls `/healthz` in-process through
  `httpx.AsyncClient` + `ASGITransport`.

### Frontend

- Vite React TS template (React 19, Vite 8, TypeScript 6, ESLint 10) with the demo removed:
  `src/App.css` and `src/assets/` deleted, favicon link removed from `index.html`, title set to
  "LLM Gateway Console".
- `src/index.css` reduced to a minimal reset (border-box, zero body margin, system font).
- `src/App.tsx` is a placeholder: heading plus "API keys · Playground · Usage — coming soon."
- `src/config.ts` exports `apiBaseUrl` from `VITE_API_BASE_URL`, falling back to
  `http://localhost:8000`.
- `src/vite-env.d.ts` types `VITE_API_BASE_URL` on `ImportMetaEnv`.
- No extra libraries added yet (TanStack Query, React Router, shadcn/ui and Recharts come later).

## Decisions and reasoning

1. **Monorepo with `backend/` and `frontend/` side by side.** One repo is easier to review for a
   take-home task, and a root `Makefile` gives one entry point for both halves.
2. **Root `.env` shared by backend and docker, backend can override.** `Settings` reads `../.env`
   then `.env`, so the later file wins. The paths are relative to the working directory, which is
   why `make dev-backend` runs uvicorn from `backend/`.
3. **Secrets as `SecretStr`.** `kodikrouter_api_key` and `admin_token` are masked in reprs and logs,
   which supports the rule that the KodikRouter key comes only from env and is never leaked.
4. **Empty defaults for secrets.** The app can start (and tests can run) without a `.env`; tests
   must never call the real API, so they don't need a real key.
5. **Cached `get_settings()`.** Settings are parsed once and can be injected through FastAPI
   dependencies later or overridden in tests via `dependency_overrides` / `cache_clear()`.
6. **App factory (`create_app()`).** Tests build a fresh app per test instead of sharing global
   state, and future wiring (routers, DB lifespan, exception handlers) has one obvious home.
7. **CORS exposes `X-Gateway-Deployment` and `X-Request-Id`.** The brief requires the serving
   deployment in `X-Gateway-Deployment`; browsers hide custom response headers unless they are
   exposed, so the console could not read it otherwise. Credentials are off because auth uses a
   Bearer header, not cookies.
8. **`/healthz` as the first endpoint and test.** It proves the app, the test setup
   (`asyncio_mode=auto`, `pythonpath`) and the in-process ASGI client all work before real
   features arrive. The same `AsyncClient` + `ASGITransport` pattern will be used with `respx`.
9. **Strict tooling from day one.** mypy strict with the pydantic plugin and ruff with bugbear and
   async rules are cheap to keep green when the codebase is small and expensive to adopt later.
10. **ruff/mypy target Python 3.11.** The brief says Python 3.11+, so code is checked against the
    lowest supported version.
11. **Frontend config through `VITE_API_BASE_URL`.** Only `VITE_`-prefixed variables reach the
    browser bundle. The fallback uses `||` so an empty value also falls back to localhost.
12. **No frontend libraries yet.** The scaffold stays minimal; libraries are added in the commits
    that use them.

## Open points / follow-ups

- **Python version mismatch:** `requires-python = ">=3.12"` and `.python-version = 3.12`, while
  ruff/mypy target 3.11 and the brief says 3.11+. Decide whether to lower `requires-python` to
  `>=3.11`.
- **`uv init` leftovers:** `backend/src/backend/__init__.py` (a "Hello from backend!" `main()`) and
  the `backend = "backend:main"` script in `pyproject.toml` don't match the `backend/app` layout.
- **Unused template assets:** `frontend/public/favicon.svg` and `frontend/public/icons.svg` are no
  longer referenced.
- **Template README:** `frontend/README.md` is still the Vite template text.
- **Test client warning:** FastAPI's `TestClient` warns that using `httpx` with it is deprecated in
  favor of `httpx2`. The current test uses `httpx.AsyncClient` directly, so it's unaffected.
- **Database not wired yet:** `DATABASE_URL` and `POSTGRES_*` exist in `.env.example`, but
  SQLAlchemy, asyncpg, Alembic and a docker compose file are not added yet.

## Next steps

- Provider interface + KodikRouter client (httpx, async).
- OpenAI-compatible `POST /v1/chat/completions` with streaming.
- Deployment catalog (YAML, prices as strings), routing and fallback with retry rules.
- Postgres, SQLAlchemy models, Alembic migrations.
- Hashed API keys, Bearer auth, usage and Decimal cost tracking.
- Console pages: API keys, Playground, Usage.
