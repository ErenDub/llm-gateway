# feat(models): add GET /v1/models

## Commit message

```
feat(models): add GET /v1/models

- GET /v1/models and /v1/models/{model} in OpenAI list/object format,
  protected by gateway API keys; upstream deployments never exposed
- GET /admin/catalog shows deployments in fallback order with prices as strings
- tests for auth, ordering, 404 model_not_found and no internal data leak
```

## Summary

This commit adds the first part of the OpenAI-compatible public API: model listing. Clients
that call `client.models.list()` or `client.models.retrieve(...)` with the official `openai` SDK
see the gateway's public aliases (`smart-chat`, `fast-chat`, `balanced-chat`) and nothing about
the upstream deployments behind them.

Admins get a separate view, `GET /admin/catalog`. It shows each alias with its deployments in
fallback order and the prices as exact decimal strings.

To support both views, `Catalog` now records when it was loaded (`loaded_at`), and two new schema
modules hold the OpenAI model objects and the admin catalog view.

Checks run before committing:

- `uv run pytest`: 83 passed. That is the 73 existing tests plus 7 model tests and 3 admin
  catalog tests.
- `uv run ruff check .` and `ruff format --check .`: clean.
- `uv run mypy app`: strict, clean (28 source files).
- `uv run mypy --strict tests`: clean (12 source files).
- Manual check with `TestClient` against the real `catalog.yaml`: `/v1/models` lists the three
  aliases in order; `/v1/models/smart-chat` returns 200; `/v1/models/nope/x` returns the
  OpenAI-format 404; `/admin/catalog` returns 401 without a token and the full view with one.

## Structure

```
llm-gateway/
└── backend/
    ├── app/
    │   ├── main.py                # + include v1 models router and admin catalog router
    │   ├── api/
    │   │   ├── v1/
    │   │   │   ├── __init__.py    # new (empty)
    │   │   │   └── models.py      # new: GET /v1/models, GET /v1/models/{model}
    │   │   └── admin/
    │   │       └── catalog.py     # new: GET /admin/catalog
    │   ├── catalog/
    │   │   └── loader.py          # + Catalog.loaded_at
    │   └── schemas/
    │       ├── openai.py          # new: ModelObject, ModelList
    │       └── catalog.py         # new: DeploymentOut, AliasOut, CatalogOut
    └── tests/
        ├── test_models.py         # new: 7 tests
        └── test_admin_catalog.py  # new: 3 tests
```

## Changes by area

### Catalog (`app/catalog/loader.py`)

- `Catalog` gains `loaded_at: int`, the Unix timestamp (`int(time.time())`) taken when the
  catalog object is created.
- It is listed in `__slots__` and set with `object.__setattr__`, like the other fields, so the
  catalog stays immutable.

### Schemas

`app/schemas/openai.py` (this module will also hold the chat schemas later):

| Model | Fields |
| ----- | ------ |
| `ModelObject` | `id: str`, `object: Literal["model"] = "model"`, `created: int`, `owned_by: str = "gateway"` |
| `ModelList` | `object: Literal["list"] = "list"`, `data: list[ModelObject]` |

`app/schemas/catalog.py` (admin view):

| Model | Fields |
| ----- | ------ |
| `DeploymentOut` | `name`, `provider`, `model_id`, `input_price_per_1m: str`, `output_price_per_1m: str` |
| `AliasOut` | `name`, `description`, `deployments: list[DeploymentOut]` |
| `CatalogOut` | `data: list[AliasOut]` |

`DeploymentOut.from_model` and `AliasOut.from_model` build the view from the catalog models, in
the same way as `ApiKeyOut.from_model`. Prices go through `str(Decimal)`, so `"1.00"` stays
`"1.00"` and `"0.065"` stays `"0.065"`. No float is ever involved.

### Public endpoints (`app/api/v1/models.py`)

Router: `APIRouter(prefix="/v1", tags=["models"], dependencies=[Depends(require_api_key)])`.
The catalog comes from the `get_catalog` dependency.

| Endpoint | Response |
| -------- | -------- |
| `GET /v1/models` | `ModelList` with one `ModelObject` per alias, in catalog order, `created = catalog.loaded_at` |
| `GET /v1/models/{model}` | `ModelObject` for a known alias; otherwise `catalog.get` raises `model_not_found` (404, `invalid_request_error`, `param: "model"`, `code: "model_not_found"`) |

Responses carry only the alias name, `object`, `created` and `owned_by`. Deployment names,
providers, upstream model ids and prices never appear.

### Admin endpoint (`app/api/admin/catalog.py`)

Router: `APIRouter(prefix="/admin/catalog", tags=["admin: catalog"],
dependencies=[Depends(require_admin)])`.

| Endpoint | Response |
| -------- | -------- |
| `GET /admin/catalog` | `CatalogOut`: every alias in catalog order with its description and its deployments in fallback order; prices as strings |

The handler is named `get_catalog_view` so it does not shadow the `get_catalog` dependency.

### App wiring (`app/main.py`)

`create_app()` includes the admin catalog router after the admin keys router, then the v1
models router.

### Tests

Both files use the existing fixtures: `client`, `app`, `db_session`, `create_api_key`,
`admin_headers`, and the fixture catalog with `test-chat` (3 deployments) and `test-single`
(1 deployment).

`tests/test_models.py` (7 tests):

| Area | What is checked |
| ---- | --------------- |
| Auth | No key gives 401 `invalid_api_key`; a revoked key gives 401 `invalid_api_key` |
| List | 200, `object == "list"`, ids exactly `["test-chat", "test-single"]` in that order; each item has `object == "model"`, `owned_by == "gateway"` and an `int` `created` equal to `catalog.loaded_at` |
| No leak | No deployment name, provider, upstream `model_id` or price from the loaded catalog appears anywhere in the response text |
| `last_used_at` | After the call, the key's `last_used_at` equals Postgres `now()` |
| Retrieve | `GET /v1/models/test-chat` returns the exact `ModelObject` |
| Unknown model | `GET /v1/models/nope` gives a 404 OpenAI error with `code == "model_not_found"` and `param == "model"` |

`tests/test_admin_catalog.py` (3 tests):

| Area | What is checked |
| ---- | --------------- |
| Auth | No admin token gives 401 `invalid_api_key` |
| Order | Aliases `test-chat`, `test-single`; `test-chat` deployments are `primary`, `secondary`, `tertiary`; `test-single` has `test-single.only`; description is returned |
| Prices | The first deployment equals the full expected object with `"1.00"` / `"2.00"`; the raw body contains `"input_price_per_1m":"1.00"`; every price in the response is a JSON string |

## Decisions and reasoning

1. **Aliases only on the public API.** Clients choose an alias, and the gateway picks the
   deployment and does the fallback. Exposing upstream ids or providers would leak routing
   details and invite clients to depend on them.
2. **`created` from `loaded_at`.** The catalog has no per-model creation date. The load time is
   stable for the life of the process and is a real `int`, which is what the OpenAI SDK expects.
3. **Leak test built from the catalog.** The test collects the hidden values from the loaded
   catalog instead of hard-coding them, so it stays correct if the fixture catalog changes.
4. **`{model:path}` in the retrieve route.** A plain `{model}` would not match a name with a
   slash, and FastAPI would answer with its own 404 body. With `:path`, a name like `nope/x`
   still reaches `catalog.get` and gets the OpenAI-format `model_not_found` error.
5. **Prices as strings in the admin view.** A JSON number would be parsed as a float by most
   clients. Strings keep the exact value from the catalog file, in line with the rule that cost
   uses `Decimal` only.
6. **Separate routers for public and admin.** Each router has its own auth dependency, so a
   public route can't accidentally be served with admin auth, or the other way round.

## Open points / follow-ups

- **`loaded_at` changes on every restart.** `created` is therefore not stable across deploys.
  That's fine for listing, but a per-alias date in the catalog would be needed if clients ever
  rely on it.
- **`GET /v1/models` updates `last_used_at`.** This is the same as for any authenticated call,
  and it is throttled to once a minute per key.
- **No `{model:path}` test with a slash.** The slash case was checked by hand only.

## Next steps

- Provider interface and KodikRouter client (httpx, async).
- `POST /v1/chat/completions` protected by `require_api_key`, resolving `model` through
  `get_catalog`.
- Fallback across an alias's deployments with retries on timeout, connection errors, 429, 502,
  503 and 504.
