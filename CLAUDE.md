# Project: LLM Gateway & Usage Console (take-home task)

## Hard requirements from the brief — never change these
- Backend: Python 3.11+, FastAPI. Frontend: React + TypeScript.
- POST /v1/chat/completions must work with the official `openai` Python SDK by changing only base_url and api_key.
- Supported request fields: model, messages, temperature, max_tokens, stream, stream_options.
- Upstream: KodikRouter POST /v1/chat/completions, base https://api.kodikrouter.ru/v1, async HTTP client (httpx), behind a provider interface.
- Fallback is implemented in the gateway. NEVER use KodikRouter's `models`, `route`, or `kodikrouter/auto` params.
- Retry on: timeout, connection error, 429, 502, 503, 504 — only before any output reaches the client. Never retry 400, 401, 402, 403, 404.
- Return the serving deployment in the `X-Gateway-Deployment` header.
- Cost uses Decimal only, never float. Prices are strings in YAML.
- API keys stored hashed; plain key shown once. Auth: `Authorization: Bearer <key>`.
- Errors in OpenAI error format: {"error": {"message","type","param","code"}}.
- Postgres + Alembic migrations. Tests: pytest + respx; tests NEVER call the real API.
- KodikRouter key only from env (.env); never commit it.

## Stack
- backend/: uv, FastAPI, pydantic v2, pydantic-settings, httpx, SQLAlchemy 2.0 async + asyncpg, Alembic, pytest, pytest-asyncio, respx, ruff, mypy strict.
- frontend/: Vite, React, TS, TanStack Query, React Router, shadcn/ui, Recharts.

## Layout (backend/app)
config.py, main.py, db/, api/v1/, api/admin/, api/deps.py, schemas/, catalog/, providers/, routing/, billing/, usage/, security/, services/

## Working rules
- Do ONLY the task in the current prompt. Don't touch unrelated files.
- Don't run git commit — I commit myself.
- After changes: run `cd backend && uv run pytest && uv run ruff check . && uv run mypy app` (or `npm run build` for frontend) and fix failures.
- Keep functions small, type everything, no TODO stubs left behind.
- At the end, list changed files and suggest a Conventional Commit message.

## Frontend structure rules (frontend/src)

### Components
- Shared, reusable components go in `src/ui/`.
- Page-specific components are colocated with their page:

  src/pages/<pageName>/
  ├── _components/   # components used ONLY by this page
  └── index.tsx      # the page entry

- Never put page-specific components in `src/ui/`.
- If a `_components` component starts being used by 2+ pages, move it to `src/ui/`.
- One component per file, PascalCase file names (e.g. `StatsCard.tsx`).
- Page folder names use camelCase (e.g. `userProfile/`).
- Page-only hooks go in `src/pages/<pageName>/_hooks/` (camelCase file names starting with `use`, e.g. `useStreamingChat.ts`); hooks used by 2+ pages go in `src/api/` (data) or `src/lib/` (other).

### Exceptions and non-components
- shadcn/ui generated primitives live in `src/ui/primitives/` and keep shadcn's file names
  (lowercase, may export several parts) so `npx shadcn add` keeps working. Don't hand-edit
  their names.
- Non-component code stays outside these folders: `src/api/` (client, queries, generated
  types), `src/auth/`, `src/lib/` (formatting, time helpers), `src/test/` (MSW, render helpers).
- Page tests live next to the page entry: `src/pages/<pageName>/index.test.tsx`.
- Files in `src/ui/` must never import from `src/pages/`.