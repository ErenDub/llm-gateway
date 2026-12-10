# feat(auth): add API key generation, hashing and bearer auth

## Commit message

```
feat(auth): add API key generation, hashing and bearer auth

- gw_ keys from secrets.token_urlsafe, stored as HMAC-SHA256 with a server pepper
- require_api_key dependency: bearer parsing, hashed lookup, revoked check,
  throttled last_used_at update, OpenAI-format 401s
- require_admin dependency with constant-time comparison; empty token never matches
- unit tests for key helpers and admin auth
```

## Summary

This commit adds authentication for both kinds of caller. Client API keys look like `gw_<random>`.
They are shown in full only once, and the database stores just an HMAC-SHA256 digest keyed with a
server-side pepper (`KEY_PEPPER`). Two FastAPI dependencies use them:

- `require_api_key` authenticates `/v1` requests against the `api_keys` table.
- `require_admin` protects `/admin` endpoints with the `ADMIN_TOKEN` from the environment.

Both read `Authorization: Bearer <token>` and reject with OpenAI-format 401 errors. No route uses
either dependency yet.

Checks run before committing:

- `uv run pytest`: 27 passed (13 key helper tests + 6 admin auth tests + 8 existing).
- `uv run ruff check .` and `ruff format --check .`: clean.
- `uv run mypy app tests`: strict, clean (19 source files).

## Structure

```
llm-gateway/
├── .env.example                   # + KEY_PEPPER with generation command
└── backend/
    ├── app/
    │   ├── config.py              # + key_pepper: SecretStr
    │   ├── security/
    │   │   ├── __init__.py        # new
    │   │   └── keys.py            # new: pure key helpers
    │   └── api/
    │       └── deps.py            # new: AuthenticatedKey, bearer, require_api_key, require_admin
    └── tests/
        ├── test_security_keys.py  # new
        └── test_deps_admin.py     # new
```

## Changes by area

### Configuration

- `Settings.key_pepper: SecretStr`, empty by default.
- `.env.example` gains `KEY_PEPPER=`. Its comment gives the command
  `python3 -c "import secrets; print(secrets.token_urlsafe(32))"` and warns that changing the
  pepper invalidates every existing key.

### Key helpers (`app/security/keys.py`)

These are pure functions with no settings or DB imports.

| Function | Behaviour |
| -------- | --------- |
| `generate_key()` | `"gw_" + secrets.token_urlsafe(32)`, 46 characters |
| `hash_key(key, pepper)` | HMAC-SHA256 hex digest (64 chars); `ValueError` if the pepper is empty |
| `display_prefix(key)` | First 12 characters, safe to store and show in the console |
| `looks_like_key(value)` | Starts with `gw_` and is 35–131 characters long |
| `safe_equals(a, b)` | `hmac.compare_digest` on UTF-8 bytes |

### Client auth (`app/api/deps.py`)

- `AuthenticatedKey(id, name)` is a frozen dataclass returned to route handlers.
- `bearer = HTTPBearer(auto_error=False)`. Swagger shows an Authorize button. A missing header,
  a non-Bearer scheme or an empty token gives `None`, so we raise our own errors instead of
  FastAPI's 403.
- `require_api_key` returns these responses:

  | Situation | Response |
  | --------- | -------- |
  | No credentials | 401 "You didn't provide an API key. Use 'Authorization: Bearer <key>'." |
  | Malformed key, unknown hash, or revoked key | 401 "Incorrect API key provided." |
  | Valid key | `AuthenticatedKey`, after a throttled `last_used_at` update |

- The `last_used_at` update is one `UPDATE … WHERE id = :id AND (last_used_at IS NULL OR
  last_used_at < now() - interval '60 seconds')`, followed by a commit.

### Admin auth (`app/api/deps.py`)

`require_admin` compares the Bearer token to `ADMIN_TOKEN` with `safe_equals`. A missing or wrong
token gets 401 "Invalid admin token.". If `ADMIN_TOKEN` is empty, every request is rejected before
any comparison, and a warning is logged once per process.

### Tests

- `test_security_keys.py` covers:
  - key prefix, uniqueness over 1000 calls, and `looks_like_key`
  - `hash_key`: deterministic, 64 hex chars, different for different keys and peppers, raises on
    an empty pepper
  - the length of `display_prefix`
  - rejection of `""`, `"sk-abc"` and `"gw_"`
  - `safe_equals`
- `test_deps_admin.py` sets up the app like this:
  - It builds the app with `create_app()`, adds a test-only `GET /_test/admin` route that depends
    on `require_admin`, and overrides `get_settings`.
  - It covers no header, wrong token, `Basic` scheme, the correct token (200), and an empty
    configured token with both an empty and a non-empty Bearer.
  - Every rejection test checks the full OpenAI error body.

## Decisions and reasoning

1. **HMAC with a pepper instead of plain SHA-256.** If someone gets a database dump without the
   pepper, they can't check guessed keys against the stored hashes offline. Keys have 256 bits of
   entropy, so a slow KDF such as bcrypt or argon2 isn't needed. A fast deterministic hash also
   allows an indexed `WHERE key_hash = …` lookup.
2. **Pure helpers in `security/keys.py`.** The pepper is passed in as an argument, so the module
   can be tested without settings, and the admin CLI and API can reuse it.
3. **One message for unknown and revoked keys.** A caller can't tell whether a key ever existed.
4. **`looks_like_key` before hashing.** Obviously wrong values, such as an OpenAI `sk-` key sent
   by mistake, are rejected without a DB round trip.
5. **Throttled `last_used_at` in SQL.** The database decides whether to write, using its own
   clock, so there's no read-modify-write race and no write on every request. The value is
   accurate to about a minute, which is enough for the console.
6. **`HTTPBearer(auto_error=False)`.** FastAPI's default returns 403 `{"detail": ...}`. OpenAI
   returns 401 in its own format, and the SDK maps that to `AuthenticationError`.
7. **An empty `ADMIN_TOKEN` locks admin instead of opening it.** A missing setting must not
   allow `Bearer ` (or anything else) to match an empty string. The warning is logged through a
   `functools.cache` function so it appears once and doesn't fill the logs.

## Open points / follow-ups

- **`require_api_key` has no tests yet.** It needs an `api_keys` row. The tests will come with the
  key admin endpoints or a DB test fixture.
- **An empty `KEY_PEPPER` gives a 500.** `hash_key` raises `ValueError`, which the generic handler
  logs and turns into "Internal server error". A startup check could fail fast instead.
- **`ApiKey` docstring is stale.** It still says "SHA-256 hash" and should say HMAC-SHA256.
- **`key_prefix` column is `String(16)`.** `display_prefix` stores 12 characters, so this fits.

## Next steps

- Admin endpoints to create, list and revoke API keys (`api/admin/`), returning the plain key
  once.
- Provider interface and KodikRouter client (httpx, async).
- `POST /v1/chat/completions` protected by `require_api_key`.
