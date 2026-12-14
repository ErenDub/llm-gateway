# feat(console): add requests table and provider error rate

## Commit message

```
feat(console): add requests table and provider error rate

- recent requests table filterable by key, model and status, with pagination;
  filters, page and selected request kept in the URL
- status badges for errors, interrupted and cancelled streams; fallback rows
  highlighted with their attempt count; cost shown from the decimal string
- request detail sheet with served-by, tokens, cost, TTFT, error and attempts
- error rate per provider and per deployment from upstream attempts, with an
  option to exclude injected faults
- attempts list and status badge moved to src/ui/ (shared by two pages)
- independent loading, empty and error states per section; MSW tests
```

## Summary

The usage page showed totals and a daily chart. It now also lists individual requests, opens one
with all its upstream attempts, and shows how often each provider and deployment fails. No
backend code changed.

There are six parts:

- **Data.** `useRequests` and `useProviderStats` queries.
- **URL state.** Filters, page and open request, read and written through typed hooks.
- **Table.** Filters, 25 rows per page and pagination.
- **Detail.** A side sheet for one request.
- **Provider rates.** A card with a bar per vendor or deployment.
- **Shared components.** Attempts list, stat and status badge in `src/ui/`.

Checks run before committing (frontend only, since the backend is unchanged):

- `npm test -- --run`: 332 passed in 26 files.
- `npm run lint`: clean.
- `npm run build`: passes with no chunk size warning. The largest chunk is 416 kB.

The page was **not** tried in a browser or against a running gateway.

To check that the page tests can fail, the code was broken one way at a time: cost not formatted,
the key filter not sent, a wrong page offset, the injected faults switch ignored, no "Injected"
badge and a hidden provider error. Each made at least one test fail.

## Structure

```
llm-gateway/
└── frontend/
    └── src/
        ├── api/queries.ts         # changed: useRequests, useProviderStats
        ├── lib/format.ts          # changed: request time, percentage
        ├── lib/uuid.ts            # new: ID check for URL params
        ├── test/handlers.ts       # changed: request log and provider stats
        ├── ui/
        │   ├── AttemptsList.tsx   # moved from playground, with AttemptRow.tsx
        │   ├── Stat.tsx           # moved from playground
        │   ├── RequestStatusBadge.tsx   # new
        │   └── primitives/sheet.tsx     # new: shadcn
        ├── pages/usage/
        │   ├── _hooks/            # new: useFilterParams, useRequestParam
        │   ├── _components/       # new, see below
        │   ├── index.tsx          # changed: table, sheet and provider card
        │   ├── index.test.tsx     # changed: page tests
        │   └── searchParams.test.tsx    # new: URL state tests
        └── pages/playground/      # changed: imports the shared components
```

There is no migration and no new dependency.

## Changes by area

### Data (`src/api/queries.ts`)

- `useRequests` calls `GET /admin/requests` with the range, filters, `limit` and `offset`.
- `useProviderStats` calls `GET /admin/usage/providers` with the range and `include_injected`.
- Both keep the previous data while loading and refetch every 30 s, but not while the tab is
  hidden.

### URL state

| Parameter | Meaning | If missing or invalid |
| --------- | ------- | --------------------- |
| `key` | API key ID | All keys |
| `model` | Model alias | All models |
| `status` | `ok` or `error` | All |
| `page` | 1-based | 1 |
| `request` | Open request ID | Sheet closed |

- Changing a filter or the date range returns to page 1.
- Filter and sheet changes replace the history entry. Page changes add one, so Back returns to
  the previous page.
- A page past the end is replaced with the last page.

### Table (`_components/RecentRequestsCard.tsx` and others)

- **Filters.** Key (revoked keys included and marked), model, and All, OK or Errors. "Reset
  filters" shows only when one is active. If a list fails to load, "All" still works.
- **Columns.** Time, key, model, served by, status, tokens, cost, latency and attempts.
- **Time.** The local time, with the date unless it is today, and the exact time in a tooltip.
- **Fallback.** More than one attempt shows in amber as "2 · fallback".
- **Rows.** Open with a click, Enter or Space.
- **States.** Skeleton, refresh spinner, error with "Try again", and two empty messages: no
  matches for the filters, or no requests in the period.

### Status badge (`src/ui/RequestStatusBadge.tsx`)

| Request | Badge |
| ------- | ----- |
| Cancelled | Grey "Cancelled" |
| 200 with `stream_interrupted` | Amber "Interrupted" |
| Other status below 400 | Green status code |
| 400 and above | Red status code, error code in a tooltip |

The badge is new and is used only on the usage page.

### Detail (`_components/RequestDetailSheet.tsx` and others)

- Alias, status and full time; key, deployment, vendor, provider, stream and cancelled.
- Tokens, cost, latency and, for a stream, time to first token.
- The error type and full message, the request ID with a copy button, and every attempt.
- A request that does not exist says "This request was not found".
- Closing returns focus to the row that opened it.

### Provider rates (`_components/ProviderErrorRates.tsx` and others)

- By vendor or by deployment, in the order the backend sends: highest error rate first.
- Attempts, failures, error rate and average latency. The bar turns red above 5%.
- "Include injected faults" is on by default.
- The card follows the date range, not the key or model filter.
- It sits beside the table from 1800 px wide, and below it otherwise.

### Shared components

- `AttemptsList` and `Stat` moved from the playground, since both pages use them.
- An injected failure now shows an "Injected" badge in place of the `injected:` text.
- The request ID and its copy button reuse the existing `RequestId`.

### Tests

- `pages/usage/index.test.tsx`: 53 tests, now covering the table, filters, pagination, sheet and
  provider card.
- `pages/usage/searchParams.test.tsx`: 21 tests of the URL state.
- Component tests: filters (19), table (10), provider card (7), error rate bar (5), status badge
  (9) and attempts list (8).
- `api/queries.test.tsx` and `lib/format.test.ts`: new cases.
- Playground tests and fixtures use the stored error format, `http: injected: status 503`.

## Decisions and reasoning

1. **The view lives in the URL.** A filtered page or one request can be reloaded and shared.
2. **Cost text never goes through a float.**
3. **Each section loads and fails on its own.** A provider stats error leaves the table usable.
4. **Side by side only from 1800 px.** Nine columns would otherwise scroll sideways.
5. **A tooltip button beside the switch.** A tooltip on the switch itself would take over its
   state.

## Open points / follow-ups

- **Not tried in a browser or against the real backend.**
- **The Refresh button refetches only the totals and chart.** The table and provider card wait
  for their 30 s poll.
- **The totals and chart ignore the key and model filters.**
- **An empty period shows "No requests in this period" twice,** in the chart and the table.
- **"Not found" takes about 2 s,** because the lookup retries in case the record is still being
  written.
- **The provider grouping and injected faults switch reset on reload.**
- **The chart size test stub passes its `ResizeObserver` callback nothing,** which breaks
  tooltips in page tests. One test uses its own stub.

## Next steps

- Try the page against a running gateway with seeded data and injected faults.
- Make Refresh refetch every section.
- Decide whether the totals and chart should follow the key and model filters.
