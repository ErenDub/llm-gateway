# feat(admin): add create, list and revoke key endpoints

## Commit message

```
feat(admin): add create, list and revoke key endpoints

- POST /admin/keys returns the plain key once (201, Cache-Control: no-store)
- GET /admin/keys lists keys with prefix, status, created and last-used dates
- DELETE /admin/keys/{id} revokes idempotently; 404 for unknown ids
- service layer for key management; router guarded by require_admin
```

## Summary

This commit adds the admin API for managing client API keys. An operator holding `ADMIN_TOKEN`
can now create a key, list all keys, and revoke a key. The plain key appears only in the create
response. Every other response shows the 12-character display prefix and never the hash.

The work is split into three layers:

- `schemas/keys.py` holds the request and response models.
- `services/api_keys.py` holds the database operations. It has no FastAPI imports.
- `api/admin/keys.py` holds thin route handlers that check the admin token, call the service and
  map the result to a schema.

Checks run before committing:

- `uv run pytest`: 27 passed. No new tests; the existing suite is unchanged.
- `uv run ruff check .` and `ruff format --check .`: clean.
- `uv run mypy app tests`: strict, clean (24 source files).
- Manual check with `TestClient`: `/admin/keys` and `/admin/keys/{key_id}` appear in the OpenAPI
  schema, and a request without the admin token gets a 401 in OpenAI format.
- Manual check of the schemas: names are stripped, a name of only spaces is rejected, the status
  of a key with `revoked_at` set is `revoked`, and `key_hash` is absent from the dumped model.

## Structure

```
llm-gateway/
├── CLAUDE.md                      # + services/ in the Layout line
└── backend/
    └── app/
        ├── main.py                # + include_router(admin_keys_router)
        ├── schemas/
        │   └── keys.py            # new: CreateKeyRequest, ApiKeyOut, CreatedApiKey, ApiKeyList
        ├── services/
        │   ├── __init__.py        # new (empty)
        │   └── api_keys.py        # new: create_key, list_keys, revoke_key
        └── api/
            └── admin/
                ├── __init__.py    # new (empty)
                └── keys.py        # new: admin keys router
```

## Changes by area

### Schemas (`app/schemas/keys.py`)

| Model | Fields |
| ----- | ------ |
| `CreateKeyRequest` | `name`: stripped, 1–100 characters (`Annotated` + `StringConstraints`) |
| `ApiKeyOut` | `id: UUID`, `name`, `prefix`, `status: Literal["active", "revoked"]`, `created_at`, `last_used_at: datetime \| None`, `revoked_at: datetime \| None` |
| `CreatedApiKey(ApiKeyOut)` | adds `key: str`, the plain key |
| `ApiKeyList` | `data: list[ApiKeyOut]` |

`ApiKeyOut.from_model(api_key)` maps `key_prefix` to `prefix` and sets `status` to `revoked`
when `revoked_at` is set, otherwise `active`. It always returns an `ApiKeyOut`, even when called
on `CreatedApiKey`, because the subclass also needs the plain key. The handler builds a
`CreatedApiKey` with `CreatedApiKey(**ApiKeyOut.from_model(m).model_dump(), key=plain)`.

### Service layer (`app/services/api_keys.py`)

| Function | Behaviour |
| -------- | --------- |
| `create_key(session, name, pepper)` | Generates a key, stores the HMAC hash and the display prefix, commits, refreshes so the server-generated `created_at` is loaded. Returns `(ApiKey, plain_key)`. |
| `list_keys(session)` | All keys ordered by `created_at` descending. |
| `revoke_key(session, key_id)` | `None` if the key doesn't exist. Sets `revoked_at` to the current UTC time only if it is still `NULL`, then commits and refreshes. An already revoked key is returned unchanged. |

The functions use the helpers in `app.security.keys` and take the pepper as a plain `str`.

### Admin router (`app/api/admin/keys.py`)

`APIRouter(prefix="/admin/keys", tags=["admin: keys"], dependencies=[Depends(require_admin)])`

| Route | Response |
| ----- | -------- |
| `POST /admin/keys` | 201 `CreatedApiKey`, header `Cache-Control: no-store` |
| `GET /admin/keys` | 200 `ApiKeyList` |
| `DELETE /admin/keys/{key_id}` | 200 `ApiKeyOut`, or 404 `not_found("API key not found")` |

- The pepper comes from `settings.key_pepper.get_secret_value()`. The handler gets `settings`
  through `Depends(get_settings)`.
- A `key_id` that isn't a UUID gets a 400 from the existing validation handler.
- `create_app()` includes the router right after the `/healthz` route.

## Decisions and reasoning

1. **Separate service layer.** The handlers only translate HTTP to function calls. The key logic
   can be tested with a plain `AsyncSession`, and a future admin CLI can reuse it without
   importing FastAPI.
2. **No `key_hash` field in any schema.** The response models are built field by field in
   `from_model`, not with `from_attributes`, so adding a column to `ApiKey` can't leak it into an
   API response.
3. **`status` computed, not stored.** `revoked_at` is the single source of truth, so the status
   and the timestamp can't disagree.
4. **`Cache-Control: no-store` on create.** The response contains a secret that is shown once.
   Browsers and proxies must not keep a copy.
5. **Idempotent revoke without a second write.** Revoking a revoked key keeps the original
   `revoked_at` and skips the commit, because nothing changed. The client still gets 200 with the
   current state, so retrying a DELETE is safe.
6. **`DELETE` revokes instead of deleting the row.** `requests.api_key_id` references
   `api_keys` with `ON DELETE RESTRICT`, and usage history must keep pointing at the key.
7. **Settings through `Depends(get_settings)`.** It calls the same function as `get_settings()`,
   but tests can override it with `app.dependency_overrides`.
8. **Revoke time from the app clock.** `revoked_at` uses `datetime.now(UTC)` on the app server.
   It differs from the database clock only by clock skew, which doesn't matter for an audit
   timestamp.

## Open points / follow-ups

- **No tests for the endpoints or the service.** Both need a database. They should come with a
  DB test fixture, together with the `require_api_key` tests still missing from the previous
  commit.
- **No end-to-end run against Postgres yet.** The routes are checked for registration and admin
  auth only.
- **No pagination on `GET /admin/keys`.** All keys are returned. That is fine for a console with
  a handful of keys.
- **An empty `KEY_PEPPER` still gives a 500 on create.** `hash_key` raises `ValueError`. A
  startup check would catch this earlier.

## Next steps

- DB test fixture plus tests for the admin key endpoints and `require_api_key`.
- Provider interface and KodikRouter client (httpx, async).
- `POST /v1/chat/completions` protected by `require_api_key`.
