# feat(console): add routing, query client and admin token gate

## Commit message

```
feat(console): add routing, query client and admin token gate

- React Router with keys, playground and usage routes inside an app shell
- TanStack Query with sensible retry rules; global 401 handling returns to the gate
- admin token entered once, validated against the gateway, stored locally, log out
- typed fetch client with ApiError parsed from OpenAI error bodies (incl. request id
  and network-down detection); API types generated from the backend OpenAPI schema
- shared loading, empty and error states, route error boundary, gateway health badge
- shadcn/ui + Tailwind; Vitest tests for error parsing and money formatting
```

## Summary

The frontend was a single static page. This commit turns it into the base of the console: sign in
with the admin token, move between three pages, and see loading, empty and error states. Each page
runs one real query. The real screens come in the next commits. No backend code changed.

There are five parts:

- **UI stack.** Tailwind v4, shadcn/ui, React Router, TanStack Query and lucide-react.
- **API layer.** A typed `apiFetch`, generated OpenAPI types and value formatters.
- **Sign-in.** An admin token gate with global handling of a rejected token.
- **App shell.** Layout, routes, health badge, error boundary and shared states.
- **Tests.** 12 Vitest tests, and `make test` now runs them.

Checks run before committing:

- `make test`: backend 442 passed, frontend 12 passed.
- `make lint`: clean (ruff, `mypy app` strict on 54 source files, frontend eslint).
- `npm run build`: passes. The JavaScript bundle is 435 kB (140 kB gzipped).

Also checked by hand, in headless Chrome against a stand-in backend with a dummy token:

- Sign-in: wrong token, loading button, valid token, reload, and an unreachable backend.
- A 401 on the saved token from a query and from a mutation returns to the gate. An API-key 401
  does not.
- The token appears neither in the console nor in the page HTML.
- Routes, active nav link, 404, log out, the health badge going offline and back, the tooltip,
  a page crashing on purpose, and a 375px screen.
- All three pages in loading, empty, data and server error states, plus retry and copying the
  request ID.

Against the running gateway, the client was checked with `/healthz`, two 401s and a 404.
Signing in with the real admin token was **not** tried.

To check that the money test can fail, a float conversion was added to `formatCost` for one run.
Three tests failed.

## Structure

```
llm-gateway/
├── Makefile                       # changed: test-backend and test-frontend targets
└── frontend/
    ├── package.json               # changed: dependencies, gen:api and test scripts
    ├── package-lock.json          # changed
    ├── components.json            # new: shadcn/ui config
    ├── vite.config.ts             # changed: Tailwind, @ alias, test environment
    ├── tsconfig.json              # changed: @ alias
    ├── tsconfig.app.json          # changed: @ alias
    ├── eslint.config.js           # changed: one rule off for components/ui
    └── src/
        ├── main.tsx               # changed: providers, admin gate, router
        ├── App.tsx                # changed: routes
        ├── index.css              # changed: Tailwind and theme variables
        ├── api/                   # new: client, query client, generated schema, test
        ├── auth/                  # new: token store, AdminGate, test
        ├── components/
        │   ├── AppLayout.tsx      # new
        │   ├── HealthBadge.tsx    # new
        │   ├── PageHeader.tsx     # new
        │   ├── RouteErrorBoundary.tsx  # new
        │   ├── states/            # new: loading, empty, error, request ID, test
        │   └── ui/                # new: 17 shadcn/ui components
        ├── lib/                   # new: format.ts, utils.ts, test
        └── pages/                 # new: keys, playground, usage, not found
```

There is no migration.

## Changes by area

### UI stack

- shadcn/ui with the Radix base and the Nova preset. It brought in `cn`, `next-themes` (used by
  the toast component) and the Geist font.
- `@/...` points to `src/`. It uses `paths` without `baseUrl`, which TypeScript 6 deprecates.
- `react-refresh/only-export-components` is off for `components/ui/`, where the generated files
  export helpers next to components.
- Toasts are fixed to the light theme, because there is no theme switching.

### API layer (`src/api/`, `src/lib/format.ts`)

`apiFetch` sends the admin token, an API key or nothing, and returns the data and headers.

| Situation | Result |
| --------- | ------ |
| OpenAI error body | `ApiError` with status, message, type, code, param and request ID |
| Error without that shape | `ApiError` with `Request failed with HTTP <status>` |
| Network or CORS failure | `ApiError` with status 0 and the gateway URL |
| 204 | `data` is `undefined` |
| Success that is not JSON | `ApiError` |
| Aborted request | The `AbortError` passes through |

`schema.d.ts` comes from `npm run gen:api`, which needs a backend running on port 8000.
`openapi-typescript` 7.13.0 declares TypeScript 5 as a peer, so `package.json` overrides it.

`formatCost` works on the digits of the string. It keeps every significant digit, drops trailing
zeros down to two decimals and groups thousands: `0.00001568` becomes `$0.00001568` and
`12.50000000` becomes `$12.50`.

### Sign-in (`src/auth/`)

- The token is kept in `localStorage` under `llm-gateway.adminToken`.
- `AdminGate` validates it with `GET /admin/catalog` before saving it.
- A 401 on the saved token clears it and the query cache, and shows "Your admin token is no longer
  valid." A late 401 for an older token is ignored.
- The password input binds no `value`, so React does not copy the token into the HTML.

### App shell

| Path | Page | Query |
| ---- | ---- | ----- |
| `/` | Redirects to `/playground` | |
| `/keys` | Key count | `GET /admin/keys` |
| `/playground` | Model aliases | `GET /admin/catalog` |
| `/usage` | Request count | `GET /admin/usage` |
| anything else | Page not found | |

- Queries retry once, but never on a 4xx. They stay fresh for 10s and do not refetch on focus.
- A sidebar on wide screens becomes a top bar on narrow ones.
- The health badge polls `/healthz` every 30s. No answer within 10s counts as offline.
- The error boundary resets when the path changes.
- Log out clears the token and the query cache.

### Tests

| File | What's checked |
| ---- | -------------- |
| `api/client.test.ts` | Error body parsing, network failure |
| `lib/format.test.ts` | Cost formats, a value too precise for a float, unknown input |
| `auth/adminToken.test.ts` | Set, get, clear |
| `components/states/ErrorState.test.tsx` | Message, status, code, request ID, retry |

## Decisions and reasoning

1. **Generate the API types.** They follow the backend schema instead of being copied by hand.
2. **Keep the admin token out of `VITE_` variables.** Those are built into the public bundle.
3. **Log out only on an admin 401.** A bad API key in the playground must not end the session.
4. **No retries on 4xx.** The answer will not change, and retrying delays the return to the gate.
5. **Show a generic line for unexpected errors.** Their messages can quote internal values,
   including a request header.

## Open points / follow-ups

- **The token is readable by any script on the page.** That is the cost of `localStorage`.
- **The three pages are placeholders.** They show only counts and alias names.
- **The gate, layout and pages have no automated tests.** They were checked by hand.
- **CORS allows `http://localhost:5173` by default.** Another port needs `cors_origins`.
- **The dev-only Vite devtools button can overlap "Log out".**
- **Node version.** `jsdom` needs 22.22.2+, 24.15+ or 26+, and `package.json` does not say so.
- **The README does not mention the frontend tests** that `make test` now runs.

## Next steps

- Sign in with the real admin token against a running gateway.
- Build the real keys, playground and usage screens.
- Update the README tests section.
