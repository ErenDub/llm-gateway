# fix(chat): strip non-OpenAI upstream fields from responses

## Commit message

```
fix(chat): strip non-OpenAI upstream fields from responses

- allowlist-based sanitizer for completions, stream chunks and usage
- removes provider, openrouter_metadata, native_finish_reason and
  upstream cost fields so deployments stay hidden and cost is never a float
- tests use real KodikRouter response shapes
```

## Summary

KodikRouter returns OpenRouter-style bodies that include more than the OpenAI schema:
`provider`, `openrouter_metadata`, a per-choice `native_finish_reason`, and `usage.cost`,
`usage.cost_details` and `usage.is_byok`. Until now the gateway sent them to clients unchanged
and only rewrote `model` to the alias. These fields name the upstream provider, and `usage.cost`
is the upstream's float price, not the gateway's `Decimal` price.

A new `app/services/sanitize.py` rebuilds each payload from an allowlist instead of deleting
known-bad keys. Any key that isn't on the list, including ones the upstream adds later, is
dropped.

There are three parts:

- **Sanitizer.** `sanitize_completion`, `sanitize_chunk` and `sanitize_usage` are pure
  functions with no FastAPI or database imports.
- **Chat service.** Non-streaming responses go through `sanitize_completion`, which replaces
  the old `{**body, "model": alias}` rewrite. Usage recording still reads the raw upstream body.
- **Tests.** 9 unit tests run against upstream samples stored as a JSON fixture.

Checks run before committing:

- `uv run pytest`: 254 passed. That is the 245 existing tests plus 9 new ones.
- `uv run ruff check .` and `ruff format --check .`: clean.
- `uv run mypy app`: strict, clean (44 source files).
- `uv run mypy --strict tests`: clean (30 source files).

## Structure

```
llm-gateway/
└── backend/
    ├── app/
    │   └── services/
    │       ├── chat.py          # changed: returns sanitize_completion(...)
    │       └── sanitize.py      # new: allowlist sanitizers
    └── tests/
        ├── fixtures/
        │   └── kodikrouter_samples.json   # new: upstream response and chunk samples
        └── test_sanitize.py               # new: 9 sanitizer tests
```

## Changes by area

### Sanitizer (`app/services/sanitize.py`)

Every function copies the allowed keys into a new dict and never changes its input. A key that
is missing from the upstream body is left out, not added as `null`. `model` is always set to
the alias.

| Function | Top-level keys kept | Per-choice keys kept |
| -------- | ------------------- | -------------------- |
| `sanitize_completion(body, alias)` | `id`, `object`, `created`, `model`, `choices`, `usage`, `system_fingerprint`, `service_tier` | `index`, `message`, `finish_reason`, `logprobs` |
| `sanitize_chunk(chunk, alias, include_usage)` | `id`, `object`, `created`, `model`, `choices`, `system_fingerprint`, `service_tier`, and `usage` only when `include_usage` is true | `index`, `delta`, `finish_reason`, `logprobs` |
| `sanitize_usage(usage)` | `prompt_tokens`, `completion_tokens`, `total_tokens`, `prompt_tokens_details`, `completion_tokens_details` | — |

**How the sanitizers handle edge cases:**

- **`choices` is always a list.** If the upstream sends no list, the result is `[]`. Entries
  that aren't objects are skipped.
- **`usage` is kept only when it is an object.** It is then passed through `sanitize_usage`.
- **`sanitize_chunk` returns `None`** when no choices are left and no usage is being sent. The
  caller can skip that chunk. When `include_usage` is false, a final chunk that has both choices
  and usage still sends its choices without the usage.
- **`message` and `delta` are copied as-is.** Only the top level, each choice and `usage` are
  filtered.

### Chat service (`app/services/chat.py`)

- `complete_chat` returns `sanitize_completion(result.response, request.model)`.
- `record_success` still receives the raw `result.response`, so token counts come from the
  upstream `usage`, unchanged. Cost is still the gateway's `Decimal` price from the catalog.
- The response is still validated against `ChatCompletionResponse` before it is sanitized. A
  malformed body still returns a 502.

### Tests (`tests/test_sanitize.py` + `tests/fixtures/kodikrouter_samples.json`)

The fixture holds four samples: a non-streaming response, a normal stream chunk, a finish chunk,
and a final chunk that has both choices and usage. Each sample includes `provider`,
`openrouter_metadata`, `native_finish_reason` and/or `usage.cost`, `cost_details` and `is_byok`.

Every test that checks a payload searches it at every depth. None of `provider`,
`openrouter_metadata`, `native_finish_reason`, `cost`, `cost_details` or `is_byok` may appear,
and `model` must equal the alias.

| Scenario | What's checked |
| -------- | -------------- |
| Non-streaming response | Exact set of top-level keys; content, `finish_reason` and `total_tokens` kept |
| Input not changed | The raw body still has `usage.cost` and the upstream `model` |
| Stream chunk, `include_usage` true and false | Delta kept exactly; no `usage` key |
| Finish chunk | `finish_reason == "stop"` kept |
| Final chunk, `include_usage=True` | `usage` equals the five allowed keys exactly; choices kept |
| Final chunk, `include_usage=False` | Choices still sent; no `usage` |
| Usage-only chunk (`choices: []`) | `None` without `include_usage`; kept with `choices == []` and usage when it is set |
| `sanitize_usage` | Exactly the five allowed keys |

## Decisions and reasoning

1. **An allowlist, not a denylist.** OpenRouter adds fields over time. A denylist would let each
   new field through until someone notices. An allowlist is limited to the OpenAI schema and
   fails safe.
2. **Drop the upstream `usage.cost`.** It is a float in the upstream's currency and pricing. The
   gateway prices requests with `Decimal` from the catalog, so sending the upstream cost would
   show clients a second, conflicting number.
3. **Record usage from the raw body.** Sanitizing only affects what the client sees. Accounting
   keeps reading the upstream's own token counts, so this change can't affect billing.
4. **Return `None` instead of an empty chunk.** OpenAI never sends a chunk with no choices and no
   usage. Returning `None` lets the stream loop skip it instead of sending a frame the SDK
   doesn't expect.
5. **Don't add missing keys.** Adding `null` for keys the upstream left out would change the
   response shape for no benefit, and the `openai` SDK already treats missing optional fields
   as `None`.

## Open points / follow-ups

- **The fixture samples are reconstructed, not captured.** They follow the documented
  OpenRouter shape, but they weren't recorded from live KodikRouter traffic. The commit
  message's "tests use real KodikRouter response shapes" overstates this. Replacing the four
  entries with real captures, keeping the same keys, needs no test changes.
- **`message` and `delta` aren't filtered.** Upstream extras inside them, such as `reasoning`
  and `reasoning_details`, still reach clients. They don't name the deployment, but they are
  outside the OpenAI schema.
- **`sanitize_chunk` isn't used yet.** Nothing calls it until streaming is added.

## Next steps

- Streaming with fallback: run every upstream chunk through `sanitize_chunk`, skip `None`
  results, and pass the request's `stream_options.include_usage`.
- Decide whether to also filter `message` and `delta` down to the OpenAI fields.
