# feat(billing): calculate cost with Decimal

## Commit message

```
feat(billing): calculate cost with Decimal

- cost = (in_tokens * in_price + out_tokens * out_price) / 1M, Decimal only
- single quantize of the total to 8 places (NUMERIC 18,8), ROUND_HALF_UP
- strict input checks: non-negative int tokens (bool rejected), Decimal prices
- tests with real catalog prices, rounding edges and double-rounding guard
```

## Summary

This commit adds the billing core: a pure function that turns token counts and per-1M prices
into an exact request cost. Nothing calls it yet. It is the building block that chat completions
will use to record the cost of each request once the upstream returns its `usage`.

The module uses `Decimal` only, with no float calls or float literals anywhere. The result always
has exactly 8 decimal places, the same as the `NUMERIC(18, 8)` cost column, so it can be stored
without another conversion or rounding step.

Checks run before committing:

- `uv run pytest`: 100 passed. That is the 83 existing tests plus 17 pricing tests.
- `uv run ruff check .` and `ruff format --check .`: clean.
- `uv run mypy app`: strict, clean (30 source files).
- `uv run mypy --strict tests`: clean (13 source files).
- Manual check in a Python shell:
  - 1 token at `0.005` per 1M rounds up to `0.00000001`.
  - 10¹² input and 10¹² output tokens give an exact result.
  - `True`, `1.5`, an `int` price, a negative value and `NaN` each raise the expected error.

## Structure

```
llm-gateway/
└── backend/
    ├── app/
    │   └── billing/
    │       ├── __init__.py    # new: exports calculate_cost, cost_for_deployment
    │       └── pricing.py     # new: COST_QUANTUM, ONE_MILLION, cost functions
    └── tests/
        └── test_pricing.py    # new: 17 tests (pure unit, no DB or HTTP)
```

## Changes by area

### Pricing (`app/billing/pricing.py`)

Constants:

| Name | Value | Purpose |
| ---- | ----- | ------- |
| `COST_QUANTUM` | `Decimal("0.00000001")` | 8 decimal places, matching `NUMERIC(18, 8)` |
| `ONE_MILLION` | `Decimal(1_000_000)` | Prices are quoted per one million tokens |

Functions:

| Function | Behaviour |
| -------- | --------- |
| `calculate_cost(input_tokens, output_tokens, input_price_per_1m, output_price_per_1m) -> Decimal` | Checks the inputs, computes `(input_tokens * input_price + output_tokens * output_price) / ONE_MILLION` exactly, then quantizes once to `COST_QUANTUM` with `ROUND_HALF_UP` |
| `cost_for_deployment(deployment, input_tokens, output_tokens) -> Decimal` | Thin wrapper that passes the deployment's `input_price_per_1m` and `output_price_per_1m` to `calculate_cost` |

Input checks (helpers `_check_tokens` and `_check_price`):

| Input | `TypeError` | `ValueError` |
| ----- | ----------- | ------------ |
| Token counts | Not an `int`, or a `bool` (`True` is an `int` in Python) | Less than 0 |
| Prices | Not a `Decimal` (floats and ints included) | Not finite (`NaN`, `Infinity`) or less than 0 |

The calculation runs inside `localcontext()` with a fixed context: 100 digits of precision,
`ROUND_HALF_UP`, and the `Inexact` signal trapped. If any intermediate step would ever have to
round, it raises an error instead of losing precision silently. Multiplying by an `int` and
dividing by a power of ten are exact, so with normal inputs the trap never fires.

The module docstring documents the formula and the rounding rule.

### Package exports (`app/billing/__init__.py`)

Exports `calculate_cost` and `cost_for_deployment` through `__all__`, in the same way as
`app/catalog/__init__.py`.

### Tests (`tests/test_pricing.py`)

Pure unit tests. They don't use the database, the HTTP client or any `conftest.py` fixture. The
fixture catalog is loaded straight from `tests/fixtures/catalog.yaml` when the module is imported.
Every hard-coded expected value is a `Decimal("...")` literal.

| Area | What is checked |
| ---- | --------------- |
| Zero tokens | The result is a `Decimal`, equals `Decimal("0")` and has exponent `-8` |
| Known costs (4 cases) | `1,000`/`500` at `0.065`/`0.26` → `0.00019500`; `1,234`/`567` at `4.00`/`20.00` → `0.01627600`; `1`/`0` at `0.065` → `0.00000007` (half-up); `10,000,000`/`10,000,000` at `4.00`/`20.00` → `240.00000000`. Each must match exactly, print the same and have exponent `-8` |
| No double rounding | 1 input and 1 output token at `0.005`. The parts rounded separately add up to `0.00000002`; the function must return `0.00000001`, the rounded exact sum |
| Negative tokens | `-1` and `-1000` raise `ValueError`, as input or output count |
| Non-int tokens | `True` and `1.5` raise `TypeError`, as input or output count |
| Float price | `0.065` raises `TypeError`, as input or output price |
| Negative price | `-0.01` raises `ValueError`, as input or output price |
| `cost_for_deployment` | A `Deployment` built in the test gives the same result as `calculate_cost` with the same prices, and equals `0.01627600` |
| Fixture catalog (4 cases) | For each deployment, 1,000/1,000 tokens cost `(in_price + out_price) / 1000`, quantized. Test ids are the deployment names |

The price pairs `0.065`/`0.26` and `4.00`/`20.00` are taken from the real `backend/catalog.yaml`,
so the known-cost cases match amounts the gateway will actually charge.

## Decisions and reasoning

1. **Quantize once, at the end.** Rounding the input and output parts separately and then adding
   them can be off by one unit in the last place. The double-rounding test pins this down with a
   case where the two approaches give different answers.
2. **`ROUND_HALF_UP`, not banker's rounding.** Python's default `ROUND_HALF_EVEN` is unusual in
   billing and surprising to read on an invoice. Half-up is what people expect: `0.000000065`
   becomes `0.00000007`.
3. **8 decimal places.** This matches the `NUMERIC(18, 8)` column, so the stored value is exactly
   the computed one. It is also fine enough for cheap models, where a single token can cost well
   under a cent.
4. **Strict types instead of coercion.** Accepting floats would allow binary rounding errors
   before the calculation even starts, against the "Decimal only" rule. Rejecting `bool` stops
   `True` from being counted as one token by mistake.
5. **Fixed high-precision context with `Inexact` trapped.** The default context has 28 digits,
   which is enough today, but relying on it is implicit. The local context makes exactness a
   guaranteed property, and the global context is left untouched.
6. **Reject `NaN` and `Infinity` explicitly.** The catalog loader already refuses them, but the
   function is public. Without the check, `NaN < 0` would raise a confusing
   `decimal.InvalidOperation` instead of a clear `ValueError`.
7. **Pure function, no I/O.** Cost logic is easy to test exhaustively on its own. Storing the
   cost belongs to the usage recording step, not here.

## Open points / follow-ups

- **Not wired in yet.** No endpoint calls the cost functions so far. This comes with chat
  completions and usage recording.
- **Missing `usage` from upstream.** If a response, especially a stream without
  `stream_options.include_usage`, carries no token counts, a policy is needed: record zero, or
  estimate.
- **Cached or reasoning tokens.** Only plain input and output tokens are priced. Separate rates
  for other token types would need new catalog fields and an extended formula.

## Next steps

- Provider interface and KodikRouter client (httpx, async).
- `POST /v1/chat/completions` with fallback and retries.
- Record usage per request (deployment, tokens, cost) using `cost_for_deployment`.
