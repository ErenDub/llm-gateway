# feat(catalog): load and validate model catalog from YAML

## Commit message

```
feat(catalog): load and validate model catalog from YAML

- catalog.yaml with smart-chat, fast-chat and balanced-chat, each with
  three cross-vendor deployments in fallback order
- prices must be quoted strings and are parsed to Decimal; floats/ints rejected
- rejects kodikrouter/auto, '~' alias ids and ':batch' ids
- validation: unique deployment names, non-empty deployments, non-negative prices
- catalog loaded once at startup (fail fast) and exposed via get_catalog
- tests with a dedicated fixture catalog, plus checks on the real catalog
```

## Summary

This commit adds the model catalog: the list of public aliases that clients send as `model`,
and the upstream deployments behind each one. It lives in `backend/catalog.yaml`. The order of
an alias's deployments is its fallback order. The routing code in a later commit will read this
order.

The catalog is validated with frozen Pydantic models, loaded once at startup into an immutable
`Catalog` and stored on `app.state`. Handlers get it through the `get_catalog` dependency. An
invalid or missing catalog stops the app from starting.

The commit also sets up application logging. Without it, the INFO line that lists the loaded
aliases was dropped, because the root logger defaulted to WARNING.

Checks run before committing:

- `uv run pytest`: 73 passed. That is the 54 existing tests plus 19 new catalog tests.
- `uv run ruff check .` and `ruff format --check .`: clean.
- `uv run mypy app`: strict, clean (23 source files).
- `uv run mypy --strict tests`: clean (10 source files).
- Manual check with uvicorn: the catalog loads, the alias list is logged once in the new format,
  uvicorn's own log lines are unchanged and not duplicated, and `/healthz` returns 200.
- Manual check with `CATALOG_PATH=nope.yaml`: startup logs the `CatalogError` with its
  traceback and the app refuses to start.

## Structure

```
llm-gateway/
├── .env.example                   # + LOG_LEVEL, CATALOG_PATH (relative to backend/)
├── README.md                      # + Model catalog section
└── backend/
    ├── catalog.yaml               # new: smart-chat, fast-chat, balanced-chat
    ├── pyproject.toml             # + pyyaml, dev: types-PyYAML
    ├── uv.lock
    ├── app/
    │   ├── config.py              # + log_level, catalog_path
    │   ├── logging_config.py      # new: setup_logging(level)
    │   ├── main.py                # setup_logging in create_app; catalog loaded in lifespan
    │   ├── api/
    │   │   └── deps.py            # + get_catalog(request)
    │   └── catalog/
    │       ├── __init__.py        # new: exports Catalog, CatalogError, load_catalog
    │       ├── models.py          # new: Deployment, ModelAliasConfig, ModelAlias, CatalogConfig
    │       └── loader.py          # new: CatalogError, Catalog, load_catalog
    └── tests/
        ├── conftest.py            # test_settings.catalog_path; app fixture loads the catalog
        ├── fixtures/
        │   └── catalog.yaml       # new: test-chat (3 deployments), test-single (1)
        └── test_catalog.py        # new: 19 tests
```

## Changes by area

### Catalog file (`backend/catalog.yaml`)

| Alias | Deployments, in fallback order |
| ----- | ------------------------------ |
| `smart-chat` | `anthropic/claude-opus-5.5` → `openai/gpt-5.2` → `google/gemini-4-carbon` |
| `fast-chat` | `qwen/qwen3.5-flash-02-23` → `nvidia/nemotron-3.5-lightning` → `google/gemma-3-27b-it` |
| `balanced-chat` | `mistralai/mistral-medium-3-5` → `x-ai/grok-4.20` → `deepseek/deepseek-v4.1-flash-1017:tee` |

All deployments use provider `kodikrouter`. Prices are USD per 1M tokens, copied from
KodikRouter's `GET /v1/catalog/models` on 2026-12-10, and are estimates.

### Models (`app/catalog/models.py`)

All models are frozen and use `extra="forbid"`, so a misspelled field in the YAML fails to load
instead of being silently ignored.

| Model | Fields and rules |
| ----- | ---------------- |
| `Deployment` | `name` matches `^[a-z0-9][a-z0-9._-]*$`; `provider` and `model_id` are non-empty; `input_price_per_1m` and `output_price_per_1m` are `Decimal` |
| `ModelAliasConfig` | `description: str = ""`; `deployments: tuple[Deployment, ...]` with at least one item |
| `ModelAlias(ModelAliasConfig)` | adds `name` (same pattern) |
| `CatalogConfig` | `models: dict[name, ModelAliasConfig]`; keys use the same pattern |

- **Prices** (`mode="before"`): only `str` is accepted. A float or int is rejected with
  `price must be a quoted string, e.g. "3.00"`. Text that isn't a number, NaN, infinity and
  negative values are rejected. NaN and infinity are checked before the sign, because comparing
  a NaN `Decimal` with 0 raises an error.
- **`model_id`**: `kodikrouter/auto` ("fallback must be done by the gateway"), a `~` prefix
  (moving alias) and a `:batch` suffix (batch-only variant) are each rejected with their own
  message.
- **Unique names**: a `model_validator` on `CatalogConfig` counts deployment names across all
  aliases and lists every duplicate, sorted.

### Loader (`app/catalog/loader.py`)

`load_catalog(path)` reads the file, parses it with `yaml.safe_load`, validates it with
`CatalogConfig` and returns a `Catalog`. Every failure raises `CatalogError` with the path in
the message:

| Failure | Message |
| ------- | ------- |
| Missing file | `catalog file not found: <path>` |
| Unreadable file | `cannot read catalog file <path>: <error>` |
| Invalid YAML | `invalid YAML in catalog file <path>: <parser error with line and column>` |
| Validation | `invalid catalog file <path>:` followed by Pydantic's full error list |

`Catalog` is immutable: it uses `__slots__` and read-only mappings, and setting or deleting an
attribute raises `AttributeError`.

| Method | Returns |
| ------ | ------- |
| `aliases()` | alias names in file order |
| `get(alias)` | `ModelAlias`; raises `model_not_found(alias)` (404, `model_not_found`) if unknown |
| `deployments(alias)` | the alias's deployments in catalog order; same error if unknown |
| `deployment(name)` | `Deployment \| None`, looked up by its unique name |
| `all_deployments()` | every deployment, in catalog order |
| `providers()` | the set of provider names |

### Startup and settings

- `Settings` gains `catalog_path: Path = Path("catalog.yaml")` and `log_level: str = "INFO"`.
  A relative catalog path is read from the working directory, which is `backend/` locally and
  `/app` in Docker.
- In `lifespan`, `_load_catalog_or_fail()` loads the catalog and logs
  `Loaded model catalog from <path>: aliases=[...]` at INFO. On `CatalogError` it logs the error
  with `logger.exception` and re-raises, so uvicorn refuses to start.
- `get_catalog(request)` in `deps.py` returns `request.app.state.catalog` typed as `Catalog`.
- `.dockerignore` needed no change: it doesn't exclude `catalog.yaml`, and `COPY . .` puts it in
  `/app`.

### Logging (`app/logging_config.py`)

`setup_logging(level)` sets the root logger's level and adds one stream handler with the format
`%(asctime)s %(levelname)s %(name)s: %(message)s`. It is called at the start of `create_app()`.

- It only touches the root logger. uvicorn's loggers don't propagate to it, so their format is
  unchanged and nothing is printed twice.
- The handler is named, so calling the function again (once per test via the `app` fixture)
  only updates the level and doesn't add a second handler.
- Unknown level names raise `ValueError` listing the valid names; case doesn't matter.

### Tests

- `tests/fixtures/catalog.yaml` holds stable fake data: `test-chat` with
  `test-chat.primary` (`vendor-a/model-1`, `"1.00"`/`"2.00"`), `test-chat.secondary`
  (`vendor-b/model-2`, `"0.50"`/`"1.50"`) and `test-chat.tertiary` (`vendor-c/model-3`,
  `"0.10"`/`"0.20"`), and `test-single` with `test-single.only` (`vendor-a/model-4`,
  `"3.00"`/`"15.00"`).
- `conftest.py` points `test_settings.catalog_path` at the fixture, and the `app` fixture loads
  the catalog onto `app.state`.
- `tests/test_catalog.py` (19 tests):

| Area | What is checked |
| ---- | --------------- |
| Fixture catalog | Aliases in file order; deployment order kept within an alias and in `all_deployments()` |
| Exact prices | `Decimal`, equal to `Decimal("1.00")` and printed as `"1.00"`; `"0.065"` stays `"0.065"` |
| Prices rejected | Unquoted `3.00` and `3` mention "quoted string"; `"-1.00"` is negative |
| Structure rejected | Empty deployment list; duplicate name across two aliases (message lists it); alias `Smart Chat` |
| `model_id` rejected | `kodikrouter/auto`, `~openai/gpt-luna-latest`, `openai/gpt-oss-20b:batch`, each with its own message |
| File errors | Missing file and invalid YAML give `CatalogError` with the path |
| Lookups | `get("nope")` raises 404 `model_not_found`; `deployment("test-chat.secondary")` is found, an unknown name is `None`; `providers() == {"kodikrouter"}` |
| Real catalog | Loads; contains `smart-chat`, `fast-chat`, `balanced-chat`; every alias has at least 2 deployments from at least 2 vendors (the part of `model_id` before `/`) |

The negative cases write small catalogs into `tmp_path` with `yaml.safe_dump`, so floats and
ints reach the validator unquoted, as they would from a hand-written file. The catalog tests
don't use the database.

### README and `.env.example`

- README gains a "Model catalog" section: file location, format, fallback order, the three
  aliases and their vendors, the price source and date, the validation rules, and the advice to
  use `fast-chat` for development.
- `.env.example` gains `LOG_LEVEL=INFO` and `CATALOG_PATH=catalog.yaml` (relative to
  `backend/`).

## Decisions and reasoning

1. **Prices only as quoted strings.** YAML turns `3.10` into a binary float before Pydantic sees
   it, so a value like that could already be inexact. Accepting only strings means every price
   reaches `Decimal` exactly as written.
2. **Fallback order lives in the file.** The gateway does its own fallback and never uses
   KodikRouter's `models`, `route` or `kodikrouter/auto`. Listing deployments in order makes the
   fallback chain explicit and easy to review.
3. **Fail fast at startup.** A broken catalog would otherwise surface as errors on the first
   requests. Refusing to start makes the problem visible right away.
4. **Immutable catalog.** It is shared by all requests, so nothing should be able to change it
   at runtime.
5. **Validation of `model_id`.** Moving `~` aliases can change model and price without notice,
   and `:batch` variants can't serve chat requests, so both are rejected along with
   `kodikrouter/auto`.
6. **Catalog loaded in the test `app` fixture, not through the lifespan.** `ASGITransport` does
   not run the lifespan. Running it with `asgi-lifespan` would read `get_settings()` directly,
   skipping the test settings override and loading the production catalog. It would also
   dispose the app's global DB engine after every test. Loading the catalog in the fixture
   avoids both and adds no dependency.
7. **Root handler added by hand instead of `dictConfig`.** `dictConfig` removes every handler on
   the root logger, including pytest's log-capture handler, which would break `caplog` in tests
   that build the app.

## Open points / follow-ups

- **The lifespan path itself has no automated test.** Startup loading and the fail-fast path
  were checked by hand. A test that runs startup with a missing catalog would cover it.
- **Prices are a snapshot.** They were copied by hand and will drift. Price sync from
  `GET /v1/catalog/models` is a planned extra.
- **A bad price also triggers a second error.** When a deployment fails validation, Pydantic
  also reports that the alias has fewer than one deployment. The first error is the one that
  matters.
- **`providers()` isn't checked against configured providers yet.** That check comes with the
  provider interface.

## Next steps

- Provider interface and KodikRouter client (httpx, async).
- `POST /v1/chat/completions` protected by `require_api_key`, resolving `model` through
  `get_catalog`.
- Fallback across an alias's deployments with retries on timeout, connection errors, 429, 502,
  503 and 504.
