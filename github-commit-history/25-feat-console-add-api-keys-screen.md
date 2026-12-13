# feat(console): add API keys screen

## Commit message

```
feat(console): add API keys screen

- list keys with prefix, status, created and last-used dates; All/Active/Revoked filter
- create a key by name and show the secret once with a copy button; confirm
  before closing without copying; secret kept only in dialog state
- 'Use in Playground' hands the new key to the playground via sessionStorage
- revoke with confirmation; toasts for success and failure
- loading, empty and error states; MSW-based component tests
```

## Summary

The keys page showed only a key count. An admin can now list, create and revoke keys in the
console. No backend code changed.

There are five parts:

- **Data layer.** Query hooks for the three `/admin/keys` calls and a relative time formatter.
- **Keys table.** Filter, status badges, muted revoked rows and loading, empty and error states.
- **Create dialog.** A name form, then the plain key shown once.
- **Revoke.** A confirmation on each active row.
- **Tests.** An MSW test server and 7 component tests.

Checks run before committing:

- `make test`: backend 442 passed, frontend 19 passed.
- `make lint`: clean (ruff, `mypy app` strict on 54 source files, frontend eslint).
- `npm run build`: passes. The JavaScript bundle is 476 kB (152 kB gzipped).

The screen was **not** tried in a browser or against a running gateway.

While the screen was built, temporary tests (not committed) also checked: name validation,
blocking close during a request, the clipboard fallback and manual copy, saving the key for the
playground, clearing it on revoke, and a failed revoke.

## Structure

```
llm-gateway/
└── frontend/
    ├── package.json               # changed: msw dev dependency
    ├── package-lock.json          # changed
    ├── vite.config.ts             # changed: test setup file
    └── src/
        ├── api/queries.ts         # new: query keys and API key hooks
        ├── auth/playgroundKey.ts  # new: save and clear the playground's key
        ├── components/PageHeader.tsx  # changed: optional action slot
        ├── features/keys/         # new: table, filter, dialogs, test
        ├── lib/time.ts            # new: formatRelative
        ├── pages/KeysPage.tsx     # changed: the real screen
        └── test/                  # new: MSW handlers, server, setup, render helper
```

There is no migration.

## Changes by area

### Data layer (`src/api/queries.ts`, `src/lib/time.ts`)

| Hook | Call | After success |
| ---- | ---- | ------------- |
| `useApiKeys` | `GET /admin/keys` | |
| `useCreateApiKey` | `POST /admin/keys` | Invalidates the list without waiting for it |
| `useRevokeApiKey` | `DELETE /admin/keys/{id}` | Stays pending until the list has refreshed |

`formatRelative` uses `Intl.RelativeTimeFormat` and counts whole units. Anything under a minute
is "just now". `formatDateTime` is re-exported for tooltips.

### Keys table (`src/features/keys/`)

- Columns: name, key prefix, status, created, last used ("Never" if unused) and actions.
- Created and last used are relative, with the exact date in a tooltip on hover or focus.
- All / Active / Revoked filters on the client. An empty result says, for example,
  "No revoked keys".
- With no keys at all, the empty state offers "Create key" and mentions `make seed`.

### Create dialog

- The name is trimmed, required and at most 100 characters, counted as the backend counts them.
- A request error appears under the field. It marks the field invalid when `param` is `name`.
- The dialog cannot be closed while the request is running.
- The plain key is in a read-only field that selects itself on focus. If the clipboard call
  fails, the key is selected and the user is told to press Cmd/Ctrl+C.
- Escape, ✕, an overlay click or "Done" before copying asks "Close without copying?". Copying
  or "Use in Playground" skips the question.
- The dialog is mounted only while open, so closing it discards the key. The mutation is reset
  as soon as the key arrives, so it does not stay in the React Query cache.
- "Use in Playground" is the one place the key leaves the dialog: it is saved in
  `sessionStorage` under `llm-gateway.playgroundKey`.

### Revoke

- The confirmation warns that apps using the key will get 401 errors.
- Success shows a toast, and the row becomes Revoked with no button.
- Failure shows the API's message and request ID in a toast for 10 seconds.
- If the saved playground key starts with the revoked key's prefix, it is removed.

### Tests

`src/test/` holds an in-memory fake of `/admin/keys` typed from `schema.d.ts`, a server with
per-test overrides, and `renderWithProviders`. A request without a handler fails.

`KeysPage.test.tsx` checks:

| Area | What's checked |
| ---- | -------------- |
| List | Skeletons then rows; empty state; 500 error and "Try again" |
| Create | Secret shown once, copied, gone after "Done", list refetched |
| Create error | A 400 with `param` `name` appears under the field |
| Discard | Closing an uncopied secret asks first |
| Revoke | `DELETE` gets the right id and the row shows Revoked |

## Decisions and reasoning

1. **Unmount the dialog to close it.** Nothing has to remember to clear the key. The cost is
   that it closes without a fade-out.
2. **"Done" asks too.** Without copying, it loses the key just like Escape.
3. **No closing mid-request.** Otherwise a key could be created that nobody ever sees.
4. **Match the playground key by prefix.** The saved value is only the key, and the 12-character
   prefix is enough to tell which one it is.
5. **Use the revoke promise.** The toast still appears if the refreshed list removes the row.

## Open points / follow-ups

- **The playground does not read the saved key yet.** "Use in Playground" saves it and opens
  the page, which still only lists model aliases.
- **Log out keeps the saved key.** It stays in `sessionStorage` until the tab closes.
- **Back or reload discards an uncopied key** without asking.
- **A hung create request keeps the dialog open** until the page is reloaded.
- **Relative times do not tick.** They update when the page re-renders.
- **Node version.** `msw` 3 needs 22.12+, and `package.json` does not say so.

## Next steps

- Try the screen in a browser against a running gateway.
- Make the playground use the saved key.
- Clear the saved key on log out.
