# feat(console): add playground (non-streaming)

## Commit message

```
feat(console): add playground (non-streaming)

- pick a model from the catalog (with its fallback chain), system and user
  messages, temperature and max tokens; send with the gateway key (Cmd/Ctrl+Enter)
- shows the answer, finish reason, and a null-content note for reasoning models
- metadata after each request: serving deployment, vendor, provider, attempts
  (with fallback details), tokens, cost from the usage record, latency, request id
- clear error panels per failure type, with the attempts behind the error;
  a bad playground key never logs the admin out
- copy as curl; MSW component tests
```

## Summary

The playground page only listed model aliases. It can now send a message through the gateway and
show what came back, who served it and what it cost. No backend code changed.

There are five parts:

- **Data layer.** Hooks for the catalog, chat completions and one request's usage record, and a
  React hook for the playground's key.
- **Form.** A settings panel (key, model, parameters) and a composer (system and user messages).
- **Response.** The answer, its finish reason and the metadata of the request.
- **Errors.** A panel titled by the kind of failure.
- **Tests.** MSW handlers with real response shapes, and component tests.

Checks run before committing:

- `make test`: backend 442 passed, frontend 101 passed.
- `make lint`: clean (ruff, `mypy app` strict on 54 source files, frontend eslint).
- `npm run build`: passes, with a new warning that a chunk is over 500 kB. The JavaScript bundle
  is 525 kB (166 kB gzipped), up from 476 kB.

The page was **not** tried in a browser or against a running gateway.

Also checked:

- The curl command was run through a shell with a stand-in `curl`. Quotes, backticks and newlines
  arrived unchanged and `$KEY` expanded.
- To check that the tests can fail, bugs were added one at a time: cost formatted through a float,
  chat sent with the admin token, an empty system message sent, and every 401 signing the admin
  out. Each made at least one test fail.

## Structure

```
llm-gateway/
└── frontend/
    └── src/
        ├── api/client.ts          # changed: chat types, errors keep response headers
        ├── api/queries.ts         # changed: catalog, chat and request detail hooks
        ├── auth/playgroundKey.ts  # changed: usePlaygroundKey, maskKey
        ├── features/playground/   # new: form, response, metadata, errors, tests
        ├── pages/PlaygroundPage.tsx   # changed: the real screen
        └── test/                  # changed: playground handlers, optional query client
```

There are also two new test files next to the data layer: `api/queries.test.tsx` and
`auth/playgroundKey.test.ts`. There is no migration and no new dependency.

## Changes by area

### Data layer (`src/api/`, `src/auth/playgroundKey.ts`)

| Hook | Call | Notes |
| ---- | ---- | ----- |
| `useCatalog` | `GET /admin/catalog` | Admin token |
| `useChatCompletion` | `POST /v1/chat/completions` | Playground key; returns body, gateway headers and client latency |
| `useRequestDetail` | `GET /admin/requests/{id}` | Admin token; a 404 is retried once after 500 ms, then `null` |

- A failed chat request throws `ChatError`, an `ApiError` that keeps the response headers and the
  client latency.
- `ChatCompletion` is written by hand, because `schema.d.ts` types the response as `unknown`.
- The key is an argument of `useChatCompletion`, so it does not enter the mutation cache.
- `maskKey` shows the first 7 and last 3 characters. A key of 10 or fewer is hidden entirely.

### Form (`src/features/playground/`)

- **Key.** Masked once saved, with "Change" and "Clear". Without one, a password field with a
  show/hide toggle, a "Use key" button and a link to `/keys`.
- **Model.** Defaults to `fast-chat`, or the first alias. The description and the fallback chain
  appear under it.
- **Parameters.** Temperature 0 to 2 with at most one decimal (default 0.7). Max tokens a whole
  number from 1 to 4096 (default 512).
- **Send.** Disabled without a key, a model, a user message or valid parameters, and while a
  request is running. A tooltip says why.
- The request has `stream: false`. A blank system message is left out.

### Response and metadata

- The answer is plain text with white space kept. It can be copied.
- `length` shows as "Stopped at max tokens". Other finish reasons show as they are.
- Null or blank content shows a note to try a higher max tokens.
- The metadata shows the deployment, vendor, provider, attempts, tokens, cost, server and client
  latency, time to first token if recorded, and the request ID.
- More than one attempt is flagged: "fell back after 1 failure", or "none succeeded" if the
  request failed.
- The attempts list marks failures in red and the success in green. It starts open after a
  failure.
- Cost is formatted from the API's string with `formatCost`.
- Without a usage record it says "Usage record not available" and keeps what the headers gave.
- "Copy as curl" builds the last request with `$KEY` in place of the key.

### Errors

Every panel has the message, the status, the code, the request ID and "Try again".

| Failure | Title |
| ------- | ----- |
| 401 | This API key is invalid or revoked, with "Change key" |
| 404 `model_not_found` | Unknown model |
| 400 | The request was rejected, with the parameter if given |
| 429 | Rate limited upstream |
| 502 `upstream_auth_error` or `upstream_insufficient_credits` | The gateway couldn't use its upstream account |
| 504 | The upstream timed out |
| No response | Cannot reach the gateway (no status, code or ID) |
| Anything else | Request failed |

### Tests

`src/test/handlers.ts` now also fakes `/admin/catalog`, `/v1/chat/completions` and
`/admin/requests/:id`. The chat handler answers 401 to any key but the playground key.
`renderWithProviders` accepts a query client, so a test can use the app's global error handling.

| File | Tests | What's checked |
| ---- | ----- | -------------- |
| `PlaygroundPage.test.tsx` | 32 | Key, model, parameters, send button, sending, main results and errors |
| `ChatErrorPanel.test.tsx` | 15 | Titles, details, attempts, "Change key", admin stays signed in |
| `ResponsePanel.test.tsx` | 11 | Request body, waiting state, finish reasons, copying, retry |
| `ResponseMeta.test.tsx` | 9 | Metadata, missing record, failures, copy as curl |
| `queries.test.tsx` | 7 | Headers, latency, the 404 retry |
| `playgroundKey.test.ts` | 4 | The hook and masking |
| `Composer.test.tsx` | 3 | Keyboard shortcut and blocked sending |
| `buildCurl.test.ts` | 1 | Quoting and `$KEY` |

## Decisions and reasoning

1. **A "Use key" button.** Saving on each keystroke would mask the field after one character.
2. **Keep the old key while changing it.** "Cancel" can return to it.
3. **Say "Your API key is fine" for upstream account errors.** The client cannot fix them.
4. **"none succeeded" for failed requests.** "Fell back" would suggest something served it.
5. **Show the request ID once.** After a failure it is in the error panel only.
6. **No change to the admin 401 handling.** It already applied only to admin requests; a test now
   covers it.

## Open points / follow-ups

- **No streaming.** So time to first token does not appear for requests sent from here.
- **The bundle is over Vite's 500 kB warning.** Splitting by route would reduce it.
- **The response is lost on leaving the page**, and a running request cannot be cancelled.
- **Temperature is stricter than the backend**, which accepts 0.75.
- **A request that never reached the gateway** still shows "No deployment served this request" and
  "Usage record not available".
- **Log out keeps the saved key.** It stays in `sessionStorage` until the tab closes.
- **Some cases are tested twice.** Three older test files still use their own inline mocks.

## Next steps

- Try the page in a browser against a running gateway, including injected faults.
- Add streaming.
- Clear the saved key on log out.
