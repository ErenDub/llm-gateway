# feat(console): add usage dashboard summary and chart

## Commit message

```
feat(console): add usage dashboard summary and chart

- date range with presets and custom dates, kept in the URL; browser time zone
  sent so days match local time
- cards for total requests, tokens (in/out), cost and error rate
- per-day bar chart with a cost/requests toggle (requests stacked ok/errors);
  cost text always formatted from the backend's decimal string
- loading, empty, error and background-refresh states; auto-refresh every 30 s
- route-level code splitting and vendor chunks: no chunk over 500 kB,
  recharts loads only on the usage page
```

## Summary

The usage page showed only a request count. It now shows totals and a daily chart for a chosen
date range. No backend code changed.

There are six parts:

- **Dates.** Pure helpers for presets, validation and day labels.
- **Data.** A `useUsage` query that keeps the previous range on screen and polls while visible.
- **Range.** Preset buttons and two date inputs, with the range kept in the URL.
- **Totals and chart.** Four stat cards and a per-day bar chart.
- **Bundle.** Lazy-loaded pages and separate vendor chunks.
- **Tests.** Helper, hook, chart, page and route tests.

Checks run before committing (frontend only, since the backend is unchanged):

- `npm test -- --run`: 216 passed in 19 files.
- `npm run lint`: clean.
- `npm run build`: passes with no chunk size warning. The largest chunk is 416 kB.

The page was tried in headless Chrome against a fake gateway: light and forced dark, wide and
phone widths, a 90-day range and an empty period. It was **not** tried against the real backend.

To check that the page tests can fail, the code was broken one way at a time: wrong default
grouping, previous data dropped, invalid ranges sent, the URL range ignored, the toggle not
setting the URL, a dead "Try again" and cost rounded through a float. Each made at least one
test fail.

## Structure

```
llm-gateway/
└── frontend/
    ├── package.json               # changed: recharts, react-is
    ├── package-lock.json          # changed
    ├── vite.config.ts             # changed: vendor chunk groups
    └── src/
        ├── App.tsx                # changed: lazy pages, with App.test.tsx
        ├── lib/dates.ts           # new: date helpers, with tests
        ├── api/queries.ts         # changed: useUsage
        ├── pages/usage/
        │   ├── _hooks/            # new: useRangeParams, useMetricParam
        │   ├── _components/       # new, see below; RequestCount removed
        │   ├── index.tsx          # changed: the dashboard
        │   └── index.test.tsx     # new: page tests
        └── test/                  # new: chartSize, motion; render takes a route
```

There is no migration. `recharts` and `react-is` are new dependencies. `react-is` is listed
because the copy already installed was version 17, which does not match React 19.

## Changes by area

### Dates (`src/lib/dates.ts`)

- Days are `YYYY-MM-DD` strings. Arithmetic runs in UTC, so a clock change cannot shift a day.
  The time zone only decides what "today" is.
- Presets are Today, 7, 30 and 90 days, all ending today and counting both ends.
- `validateRange` refuses a missing date, a start after the end, more than 366 days and, when
  given today's date, an end in the future.

### Data (`src/api/queries.ts`)

- `useUsage` calls `GET /admin/usage` with `from`, `to`, `tz` and `group_by` (`day` by default).
- The previous result stays on screen while a new range loads.
- It refetches every 30 s, but not while the tab is hidden.

### Range and URL

- `?from=&to=` holds the range. A missing or invalid one shows the last 7 days.
- Preset clicks replace the history entry. Date input edits add one, so Back undoes them.
- An invalid range shows a message under the inputs and sends no request.
- A note names the time zone in use.
- `?metric=cost|requests` holds the chart metric, cost by default.

### Cards (`_components/StatCard.tsx`, `UsageStats.tsx`)

| Card | Value | Second line |
| ---- | ----- | ----------- |
| Requests | Total | Errors |
| Tokens | Input plus output | In and out separately |
| Cost | `formatCost` of the backend string | "priced by the model catalog" |
| Error rate | Percentage, 1 decimal | Errors of requests |

The error rate turns amber above 5%, with a hidden "High" for screen readers. The grid has 1, 2
or 4 columns by width.

### Chart (`_components/UsageChart.tsx`)

- **Cost.** One bar per day. `Number(cost)` sets only the height; the tooltip formats the
  original string.
- **Requests.** Successful requests with errors stacked on top, a legend and a small gap between
  them. A single error among many requests stays visible.
- **Labels.** Every day up to 14, slanted when upright ones would collide. Fewer for longer
  ranges.
- **Animation.** A metric switch moves the same two bars to their new heights. It is off for
  users who ask for reduced motion. The legend's space is always reserved, so the plot does not
  resize.
- **Accessibility.** The figure has a summary label such as "Cost per day from Dec 7 to Dec 13".

### States

| State | What shows |
| ----- | ---------- |
| First load | Card skeletons and a chart-sized skeleton |
| New range loading | Previous numbers, with a spinner in the header |
| No requests | Cards with zeros; "Open the Playground" and "Last 30 days" instead of the chart |
| Error | Message and "Try again"; the date range stays usable |
| Failed background refresh | The error above the last data |

The header has a Refresh button and the time of the last update.

### Bundle

| Chunk | Size | Loaded |
| ----- | ---- | ------ |
| `charts` (recharts and d3) | 416 kB | Usage page only |
| `react` | 257 kB | At start |
| `index` | 148 kB | At start |
| `query` | 35 kB | At start |

Each page has its own chunk, with a spinner while it loads. About 441 kB of JavaScript loads at
start, down from 539 kB before this commit.

### Tests

- `lib/dates.test.ts`: 44 tests.
- `pages/usage/index.test.tsx`: 28 tests of the range, totals, chart and states.
- `pages/usage/_components/UsageChart.test.tsx`: 15 tests.
- `App.test.tsx`: 3 tests that each page loads on demand inside the layout.
- `api/queries.test.tsx`: new cases for `useUsage`.

## Decisions and reasoning

1. **The range and metric live in the URL.** A view can be reloaded, shared and reached with
   Back.
2. **Cost text never goes through a float.** Only bar heights and axis ticks use numbers.
3. **The same bars serve both metrics.** Separate bars blanked the chart on every switch.
4. **Gray and red.** Theme variables give light and dark values, and the theme has no success
   color.
5. **Check the import graph, not only chunk sizes.** A shared dependency could have made the
   start of the app load the chart chunk.

## Open points / follow-ups

- **Not tried against the real backend.**
- **Dark mode was forced for the check.** The app has no switch for it yet.
- **Red against gray is weaker for color-blind readers in dark mode.** The gap, legend and
  tooltip text back it up.
- **No table view of the chart's daily values.**
- **Bars start moving about 40–100 ms after a metric switch**, seemingly inside Recharts.
- **The cost card drops trailing zeros:** `0.01845210` shows as `$0.0184521`.
- **A saved link holds fixed dates,** so no preset is highlighted when it is opened later.

## Next steps

- Try the page against a running gateway with seeded data.
- Add the requests table and provider error rates in the space left below the chart.
