# LLM Gateway & Usage Console

A FastAPI gateway that exposes an OpenAI-compatible `POST /v1/chat/completions` API on top of
KodikRouter, so the official `openai` SDK works by changing only `base_url` and `api_key`. The
gateway handles fallback across deployments itself, tracks usage and cost per API key, and comes
with a React + TypeScript console for managing keys, trying prompts and viewing usage.

## Quick start

Requirements: Python 3.11+ with [uv](https://docs.astral.sh/uv/), Node.js with npm.

```bash
cp .env.example .env   # then set KODIKROUTER_API_KEY and ADMIN_TOKEN
make install           # uv sync (backend) + npm install (frontend)
make dev-backend       # http://localhost:8000
make dev-frontend      # http://localhost:5173
```

### Run with Docker

Requirements: Docker with Compose v2.

```bash
cp .env.example .env   # then set KODIKROUTER_API_KEY and ADMIN_TOKEN
make up                # build and start Postgres + backend in the background
```

Open http://localhost:8000/docs for the API docs. Use `make logs` to follow backend logs,
`make ps` to check container status, `make db-shell` for a psql shell, and `make down` to stop.

## Tests

```bash
make test
```

Tests use pytest + respx and never call the real KodikRouter API.

## Architecture

TBD

## Key decisions & trade-offs

TBD

## Done / not done

TBD

## Known limitations & next steps

TBD

## Usage examples

TBD

## How I used AI tools

TBD
