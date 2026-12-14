# chore: add frontend to docker compose

## Commit message

```
chore: add frontend to docker compose

- multi-stage image: node builds the console, unprivileged nginx serves it on :5173
- nginx proxies /v1, /admin and /healthz to the backend (same origin, no CORS),
  with buffering off for SSE streaming and long read timeouts for slow models
- SPA fallback for deep links; immutable caching for hashed assets
- backend healthcheck; the console starts once the backend is healthy
- one command starts db, backend and console; README quick start updated
```

## Summary

`make up` started Postgres and the backend, and the console had to be run separately with the Vite
dev server. It now starts all three, and the console is at http://localhost:5173. No backend code
changed.

There are five parts:

- **Base URL.** The console can call the gateway on its own origin.
- **nginx.** Serves the build and proxies the API.
- **Image.** A multi-stage Dockerfile for the frontend.
- **Compose and Makefile.** A backend healthcheck, the `frontend` service and new targets.
- **README.** Quick start, services table and development mode.

Checks run before committing:

- `npm test -- --run`: 338 passed in 27 files.
- `npm run lint`: clean.
- `npm run build`: passes.
- `docker compose config -q`: valid.
- `docker build -t llm-gateway-frontend ./frontend`: succeeds. The arm64 image is 92.9 MB on
  disk (26.7 MB compressed), of which the nginx base image is 91.3 MB.

Also checked by hand:

- **nginx, with a stub backend.** Headers and caching per path, path and query kept when proxied,
  `/v1x` not proxied, a 3 MB body rejected with 413, and streamed chunks arriving one second apart
  as the stub sent them.
- **The full stack, under a separate Compose project.** The services started in order, `/keys` and
  `/healthz` returned 200 on port 5173, `/v1/models` and `/admin/keys` returned the backend's 401,
  and `make down` removed every container.

The console was **not** tried in a browser, and no chat completion was sent through nginx to the
real backend. Backend tests were not run, since no backend code changed.

## Structure

```
llm-gateway/
├── Makefile                       # changed: logs, logs-frontend, open
├── README.md                      # changed: quick start, services, development mode
├── docker-compose.yml             # changed: backend healthcheck, frontend service
└── frontend/
    ├── Dockerfile                 # new: build and serve stages
    ├── .dockerignore              # new
    ├── nginx.conf                 # new: static files and API proxy
    ├── .env.example               # changed: empty versus unset base URL
    └── src/
        ├── config.ts              # changed: same-origin mode
        ├── config.test.tsx        # new: 6 tests
        ├── api/client.ts          # changed: network error message
        ├── ui/HealthBadge.tsx     # changed: tooltip text
        └── pages/playground/_components/CurlButton.tsx   # changed: absolute URL
```

There is no migration and no new npm dependency.

## Changes by area

### Base URL (`src/config.ts`)

| `VITE_API_BASE_URL` | Requests go to |
| ------------------- | -------------- |
| Unset | `http://localhost:8000` |
| Set but empty | Relative paths on the current origin |
| A URL | That URL |

- "Copy as curl" uses `window.location.origin` when the value is empty, since curl needs an
  absolute URL.
- The health badge tooltip and the "Cannot reach the gateway" message show
  `same origin (<origin>)`.

### nginx (`frontend/nginx.conf`)

| Path | Behaviour |
| ---- | --------- |
| `/v1`, `/admin`, `/healthz` and below | Proxied to `backend:8000`, path kept |
| `/assets/` | Cached for a year, immutable; a missing file is a 404 |
| `/index.html`, also reached by `/` and deep links | `Cache-Control: no-cache` |
| Other files | Served if present, else `index.html` |

- **Streaming.** Proxy buffering and cache are off, so tokens are not held back.
- **Timeouts.** Read and send timeouts are 300 s, for slow models and fallback.
- **Limits.** Request bodies up to 2 MB.
- **Security headers.** `nosniff`, `Referrer-Policy` and `X-Frame-Options: DENY` on the console's
  files, not on proxied API responses.
- **Gzip.** JavaScript, CSS, JSON and SVG. `text/event-stream` is left out.

### Image (`frontend/Dockerfile`)

- **Build stage.** `node:22-alpine`, with `npm ci` before the sources are copied so the layer is
  cached.
- **Serve stage.** `nginxinc/nginx-unprivileged:alpine`, running as user 101 on port 8080.
- `VITE_API_BASE_URL` is a build argument that defaults to empty. It is baked into the bundle.
- `.dockerignore` keeps `node_modules`, `dist`, `.env` files and test output out of the context.

### Compose and Makefile

- **Backend healthcheck.** Calls `/healthz` with Python, since the image has no curl.
- **`frontend` service.** Port `5173:8080`, waits for a healthy backend, restarts unless stopped.
- **Ports.** The backend stays on 8000 for curl, the SDK and `make seed`. `db` is unchanged.
- **Makefile.** `make logs` follows backend and frontend. `logs-frontend` and `open` are new.
  `up` and `down` already covered every service.

### README

- The quick start ends at logging in to the console.
- A services table and one sentence on why nginx proxies and does not buffer.
- "Run locally without Docker" is now "Development mode", and says to stop the `frontend` and
  `backend` containers first.

## Decisions and reasoning

1. **One origin instead of CORS.** The bundle needs no gateway address, so one image works on any
   host.
2. **Unset and empty mean different things.** Local development keeps working with no `.env`.
3. **A missing asset is a 404.** An old tab asking for a removed chunk does not get HTML cached as
   a script.
4. **Security headers are repeated per location.** nginx drops inherited `add_header` lines in a
   location that has its own.

## Open points / follow-ups

- **Not tried in a browser.**
- **Port 5173 is shared with the Vite dev server.** With the stack up, Vite moves to another port,
  which the default `CORS_ORIGINS` does not allow.
- **nginx resolves `backend` only at startup.** If the backend container is recreated with a new
  IP, the frontend may need a restart.
- **`Host $host` drops the port.** A redirect from the backend, such as for a trailing slash, would
  likely point to port 80. Not tested.
- **`node:22-alpine` is in maintenance.** Newer LTS lines exist.
- **The frontend service has no healthcheck.**

## Next steps

- Try the console in a browser, including a streamed reply in the playground.
- Use `$http_host` in the proxy if the redirect problem is confirmed.
- Move the build stage to a newer Node LTS.
