# feat(admin): add usage API

## Commit message

```
feat(admin): add usage API

- GET /admin/usage: totals and a time series filtered by date range, key and
  model, grouped by day, model or key; every day in range returned (zero-filled)
- time-zone aware day buckets (tz param, default UTC); dates inclusive, max 366 days
- errors counted consistently: status >= 400 or a mid-stream error_type
- GET /admin/requests (paginated, status/key/model filters) and
  GET /admin/requests/{id} with attempts
- GET /admin/usage/providers: attempt-level error rate per vendor and deployment,
  optionally excluding injected faults
- cost aggregated in SQL as NUMERIC and returned as 8-decimal strings
```

## Summary

The gateway has been recording requests and attempts, but nothing could read them back. Four
admin endpoints now expose that data for the usage console.

**Known bug:** `GET /admin/usage` with day grouping (the default) returns a 500 for some time
zone names, such as `Asia/Calcutta` and `US/Eastern`, once a row matches. See the first open
point.

There are five parts:

- **Schemas.** Response models for usage, the request log and provider statistics.
- **Filters.** Date range, time zone, API key and model, validated once and shared.
- **Queries.** Aggregates and lookups in SQL, with no FastAPI imports of their own.
- **Admin API.** Four `GET` endpoints.
- **Tests.** 29 new tests and a helper that seeds rows with explicit timestamps.

Checks run before committing:

- `uv run pytest`: 394 passed. That is the 365 existing tests plus 29 new ones.
- `make lint`: clean (ruff, `mypy app` strict on 53 source files, frontend eslint).
- `ruff format --check .`: clean.
- `uv run mypy --strict tests`: **2 errors**.
  - `test_admin_requests.py:212`: an unused `type: ignore` comment. New in this commit.
  - `test_provider_registry.py:43`: `list[FakeProvider]` is not accepted as
    `Iterable[Provider]`. It was there before.

## Structure

```
llm-gateway/
└── backend/
    ├── app/
    │   ├── api/admin/usage.py      # new: the four endpoints
    │   ├── schemas/usage.py        # new: response models
    │   ├── usage/
    │   │   ├── filters.py          # new: UsageFilters, usage_filters, utc_bounds
    │   │   └── queries.py          # new: totals, series, request log, provider stats
    │   └── main.py                 # changed: includes the router
    └── tests/
        ├── usage_factory.py        # new: add_request, SeedAttempt
        ├── test_usage_api.py       # new: 15 tests
        └── test_admin_requests.py  # new: 14 tests
```

There is no migration.

## Changes by area

### Endpoints (`app/api/admin/usage.py`)

All need the admin token.

| Endpoint | Own parameters | Result |
| -------- | -------------- | ------ |
| `GET /admin/usage` | `group_by` = `day` (default), `model`, `key` | Totals and a series |
| `GET /admin/usage/providers` | `include_injected` (default `true`) | Stats by vendor and by deployment |
| `GET /admin/requests` | `status` = `ok` or `error`; `limit` 1–200 (default 50); `offset` | One page and the total |
| `GET /admin/requests/{id}` | none | The request and its attempts; 404 if unknown |

All but the detail endpoint also take the shared filters.

### Filters (`app/usage/filters.py`)

| Parameter | Rule |
| --------- | ---- |
| `from`, `to` | Local dates, both inclusive. Default: the last 7 days, ending today in `tz` |
| `tz` | A name Python's `zoneinfo` accepts; default `UTC` |
| `api_key_id` | Optional UUID |
| `model` | Optional alias; an unknown one gives zeros |

These are 400 errors in OpenAI format: `from` after `to`, more than 366 days, an unknown `tz`,
and dates so close to the calendar limits that the arithmetic would overflow.

`utc_bounds` turns the local dates into a half-open UTC range:
`created_at >= start AND created_at < end`.

### Queries (`app/usage/queries.py`)

- **Errors.** `is_error_expr()` is `status_code >= 400 OR error_type IS NOT NULL`. Totals,
  series and the `status` filter all use it.
- **Totals.** One query. `error_rate` is 0 when there are no requests.
- **Day series.** Grouped in Postgres by the local date, then every missing day is filled with
  zeros in Python.
- **Model and key series.** Ordered by cost, highest first. A key is labelled
  `<name> · <prefix>`.
- **Request log.** Newest first, with `id` as a tie-breaker. The attempt count is a correlated
  subquery, so a page takes two queries: one for the total and one for the rows.
- **Provider stats.** Attempts joined to their requests, so the filters apply to the request.
  The vendor is the part of `model_id` before the first `/`. Ordered by error rate, then by
  attempts.

### Schemas (`app/schemas/usage.py`)

- **Cost.** Accepts only `Decimal` and serializes as a string with 8 places, such as
  `"0.00350000"`. A zero cost is `"0.00000000"`.
- **Error rate.** A float rounded to 4 places.
- **Latency.** `avg_latency_ms` is a whole number.

### Tests

| File | What's checked |
| ---- | -------------- |
| `test_usage_api.py` | 401, totals, default range, zero-filled days, time zones, model and key series, filters, 400s |
| `test_admin_requests.py` | Order, paging, status and other filters, detail, 404 and 400, provider stats, end to end |

The end-to-end test sends two real gateway requests with the upstream mocked, one of them
falling back from a 503, and reads them back through `/admin/usage` and `/admin/requests`.

## Decisions and reasoning

1. **One definition of an error.** A single SQL expression keeps totals, series and the request
   list in agreement.
2. **Aggregate in SQL.** Costs are summed as `NUMERIC` and stay `Decimal` until serialized.
3. **Fill empty days in Python.** A chart needs every day, and the database only returns days
   with requests.
4. **A successful attempt is one with no status code and no error.** That is how the recorder
   stores it, so no new column was needed.
5. **Match injected faults by their stored prefix.** The recorder writes
   `<kind>: <message>`, so the filter looks for `http: injected:` and `timeout: injected:`.
6. **Validate `group_by` by hand.** This makes the error's `param` read `group_by`.

## Open points / follow-ups

- **Day grouping fails for some time zone names.** Python accepts them and the `postgres:16`
  container does not. Of 600 names compared, Postgres rejected 97, mostly older aliases such as
  `Asia/Calcutta`, `Europe/Kiev` and `US/Eastern`. Through the endpoint, `Asia/Calcutta` and
  `US/Eastern` returned 500 with one matching row, and 200 with none. Model and key grouping
  worked. No test covers this.
- **`CET`, `EET`, `MET` and `WET` disagree.** Postgres and Python give different local times,
  so a request near midnight can drop out of the day series while staying in the totals.
- **Broken streams count as successful attempts.** A failure after the first chunk marks the
  request as an error, but not the attempt, so provider error rates leave it out.
- **`error_type` is not only mid-stream.** The commit message says so, but any `error_type`
  counts. Other failures that set it also have a status of 400 or higher.
- **The request list defaults to 7 days.** Older requests need `from`. The detail endpoint
  finds a request of any age.
- **Most validation errors name `query.<param>`.** For example `query.limit`, because the
  shared handler strips only the `body.` prefix.
- **The injected prefix is not tested against a real fault.** The provider test seeds the
  string by hand.
- **401 is tested on `/admin/usage` only.** The other three share the router-level check.
- **Totals and series are separate queries.** A request recorded between them can make the two
  differ briefly.

## Next steps

- Fix day grouping, for example by computing each day's UTC boundaries in Python, and add a
  test that seeds a row and uses `Asia/Calcutta`.
- Remove the unused `type: ignore` in `test_admin_requests.py`.
- Build the usage console on these endpoints.
