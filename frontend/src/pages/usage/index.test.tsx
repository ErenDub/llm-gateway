import {
  cleanup,
  fireEvent,
  screen,
  waitFor,
  within,
} from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { useLocation, useNavigate, useNavigationType } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Schema, UsageResponse } from '@/api/client'
import { apiBaseUrl } from '@/config'
import { addDays, browserTimeZone, daysBetweenInclusive } from '@/lib/dates'
import { formatDateTime, formatRequestTime } from '@/lib/format'
import { stubChartSize } from '@/test/chartSize'
import {
  apiKey,
  CATALOG,
  CATALOG_URL,
  errorResponse,
  gateway,
  KEYS_URL,
  PROVIDERS_URL,
  REQUEST_ID,
  REQUEST_URL,
  requestDetail,
  requestItem,
  REQUESTS_URL,
} from '@/test/handlers'
import { renderWithProviders } from '@/test/render'
import { overrideHandlers } from '@/test/server'

import { UsagePage } from '.'
import type * as UsageChartModule from './_components/UsageChart'

// Bars are counted straight after a switch, so they must not animate.
vi.mock('./_components/UsageChart', async (importOriginal) => {
  const { UsageChart } = await importOriginal<typeof UsageChartModule>()
  return {
    UsageChart: (props: Parameters<typeof UsageChart>[0]) => (
      <UsageChart {...props} isAnimationActive={false} />
    ),
  }
})

const USAGE_URL = `${apiBaseUrl}/admin/usage`
const TODAY = '2026-12-13'
const SEVEN_DAYS = { from: '2026-12-07', to: TODAY }
const THIRTY_DAYS = { from: '2026-11-14', to: TODAY }

/** The query of every usage request, in order. */
let requests: Record<string, string>[]
/** Replaces parts of the totals. By default `requests` is one per day. */
let totals: Partial<Schema<'UsageTotals'>>

/** A response as the gateway builds it: one bucket for each day in the range. */
function usageResponse(query: Record<string, string>): UsageResponse {
  const { from, to, tz, group_by } = query
  const days = daysBetweenInclusive(from, to)
  const counts = {
    requests: days,
    errors: 0,
    input_tokens: 1200,
    output_tokens: 34,
    cost: '0.01845210',
    ...totals,
  }
  const series = Array.from({ length: days }, (_, offset) => {
    const date = addDays(from, offset)
    return {
      bucket: date,
      label: date,
      requests: 1,
      errors: offset === 0 ? 1 : 0,
      input_tokens: 0,
      output_tokens: 0,
      cost: '0.00000100',
    }
  })
  const error_rate = totals.error_rate ?? 0
  return {
    from,
    to,
    tz,
    group_by,
    totals: { ...counts, error_rate },
    series,
  }
}

/**
 * Serve usage and record each query. A request waits for `hold`, and gets a 500
 * while `failing` returns true.
 */
function serveUsage({
  hold,
  failing,
}: { hold?: Promise<void>; failing?: () => boolean } = {}) {
  overrideHandlers(
    http.get(USAGE_URL, async ({ request }) => {
      const query = Object.fromEntries(new URL(request.url).searchParams)
      requests.push(query)
      await hold
      if (failing?.()) return errorResponse(500, 'Boom.')
      return HttpResponse.json(usageResponse(query))
    }),
  )
}

beforeEach(() => {
  requests = []
  totals = {}
  stubChartSize(800)
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date(2026, 11, 13, 12, 0))
  serveUsage()
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

/** Shows where the router is, and can go back. */
function Location() {
  const { search } = useLocation()
  const action = useNavigationType()
  const navigate = useNavigate()
  return (
    <>
      <output data-testid="search">{search}</output>
      <output data-testid="action">{action}</output>
      <button onClick={() => void navigate(-1)}>Back</button>
    </>
  )
}

function renderPage(route = '/usage') {
  renderWithProviders(
    <>
      <UsagePage />
      <Location />
    </>,
    undefined,
    route,
  )
}

const search = () => screen.getByTestId('search').textContent
const action = () => screen.getByTestId('action').textContent
const fromInput = () => screen.getByLabelText<HTMLInputElement>('From')
const toInput = () => screen.getByLabelText<HTMLInputElement>('To')
const button = (name: string) => screen.getByRole('button', { name })
const pressed = () =>
  within(screen.getByRole('group', { name: 'Date range' }))
    .queryAllByRole('button', { pressed: true })
    .map((item) => item.textContent)
const card = (title: string) => screen.getByRole('group', { name: title })
const lines = (title: string) =>
  Array.from(card(title).querySelectorAll('p'), (line) => line.textContent)
const perDay = () => screen.getByRole('region', { name: 'Per day' })
const chart = () => screen.findByRole('figure')
const bars = () =>
  screen.getByRole('figure').querySelectorAll('.recharts-bar-rectangle path')
const metric = (name: string) =>
  within(screen.getByRole('group', { name: 'Chart metric' })).getByRole(
    'button',
    { name },
  )

/** Waits for the totals of a range, which count one request per day. */
const shown = ({ from, to }: { from: string; to: string }) =>
  waitFor(() => {
    const count = String(daysBetweenInclusive(from, to))
    expect(within(card('Requests')).getByText(count)).toBeTruthy()
  })

const query = (range: { from: string; to: string }) => ({
  ...range,
  tz: browserTimeZone(),
  group_by: 'day',
})

describe('UsagePage range', () => {
  it('asks for the last 7 days, by day, in the browser zone', async () => {
    renderPage()

    await shown(SEVEN_DAYS)
    expect(requests).toEqual([query(SEVEN_DAYS)])
    expect(fromInput().value).toBe(SEVEN_DAYS.from)
    expect(toInput().value).toBe(SEVEN_DAYS.to)
    expect(fromInput().max).toBe(TODAY)
    expect(toInput().max).toBe(TODAY)
    expect(pressed()).toEqual(['7 days'])
    expect(screen.getByText(`Times in ${browserTimeZone()}`)).toBeTruthy()
  })

  it('uses the range in the URL', async () => {
    const range = { from: '2026-11-01', to: '2026-11-05' }

    renderPage('/usage?from=2026-11-01&to=2026-11-05')

    await shown(range)
    expect(requests).toEqual([query(range)])
    expect(fromInput().value).toBe(range.from)
    expect(toInput().value).toBe(range.to)
    expect(pressed()).toEqual([])
  })

  it.each([
    ['only one end', 'from=2026-11-01'],
    ['text that is not a date', 'from=soon&to=2026-11-05'],
    ['a day that does not exist', 'from=2026-02-30&to=2026-03-05'],
    ['ends in the wrong order', 'from=2026-11-05&to=2026-11-01'],
    ['more than 366 days', 'from=2025-01-01&to=2026-11-01'],
    ['a future date', 'from=2026-12-01&to=2026-12-20'],
  ])('falls back to 7 days for %s in the URL', async (_, params) => {
    renderPage(`/usage?${params}`)

    await shown(SEVEN_DAYS)
    expect(requests).toEqual([query(SEVEN_DAYS)])
    expect(pressed()).toEqual(['7 days'])
  })

  it('keeps the previous numbers while 30 days load', async () => {
    renderPage()
    await shown(SEVEN_DAYS)
    let release = () => {}
    serveUsage({ hold: new Promise((resolve) => (release = resolve)) })

    fireEvent.click(button('30 days'))

    expect(search()).toBe('?from=2026-11-14&to=2026-12-13')
    expect(action()).toBe('REPLACE')
    await waitFor(() =>
      expect(requests).toEqual([query(SEVEN_DAYS), query(THIRTY_DAYS)]),
    )
    expect(within(card('Requests')).getByText('7')).toBeTruthy()
    expect(screen.getByText('Updating…')).toBeTruthy()
    expect(screen.queryByText('Loading usage…')).toBeNull()

    release()

    await shown(THIRTY_DAYS)
    expect(screen.queryByText('Updating…')).toBeNull()
    expect(pressed()).toEqual(['30 days'])
  })

  it.each([
    ['Today', TODAY],
    ['90 days', '2026-09-15'],
  ])('switches to %s', async (name, from) => {
    renderPage()

    fireEvent.click(button(name))

    await shown({ from, to: TODAY })
    expect(search()).toBe(`?from=${from}&to=${TODAY}`)
    expect(pressed()).toEqual([name])
  })

  it('pushes a date typed into an input, so Back undoes it', async () => {
    renderPage()
    await shown(SEVEN_DAYS)

    fireEvent.change(fromInput(), { target: { value: '2026-12-01' } })

    await shown({ from: '2026-12-01', to: TODAY })
    expect(action()).toBe('PUSH')

    fireEvent.click(button('Back'))

    await waitFor(() => expect(fromInput().value).toBe(SEVEN_DAYS.from))
  })

  it.each([
    ['From', '2026-12-14', 'Start date must be before the end date'],
    ['From', '2025-01-01', 'Choose a range of at most 366 days'],
    ['From', '', 'Enter a start and end date'],
    ['To', '2026-12-20', 'Dates cannot be after today'],
  ])('rejects %s "%s" without a request', async (label, value, message) => {
    renderPage()
    await shown(SEVEN_DAYS)
    const input = () => screen.getByLabelText<HTMLInputElement>(label)

    fireEvent.change(input(), { target: { value } })

    expect(screen.getByRole('alert').textContent).toBe(message)
    expect(input().value).toBe(value)
    expect(input().getAttribute('aria-invalid')).toBe('true')
    expect(search()).toBe('')

    // A request for the bad range would be recorded before this later one.
    fireEvent.click(button('30 days'))

    await shown(THIRTY_DAYS)
    expect(requests).toEqual([query(SEVEN_DAYS), query(THIRTY_DAYS)])
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('drops an invalid draft when the active preset is clicked', async () => {
    renderPage()
    await shown(SEVEN_DAYS)
    fireEvent.change(fromInput(), { target: { value: '' } })

    fireEvent.click(button('7 days'))

    expect(screen.queryByRole('alert')).toBeNull()
    expect(fromInput().value).toBe(SEVEN_DAYS.from)
  })
})

describe('UsagePage totals', () => {
  it('shows each total, with the cost digit for digit', async () => {
    totals = {
      requests: 12_345,
      errors: 67,
      error_rate: 67 / 12_345,
      input_tokens: 1_200_000,
      output_tokens: 34_567,
    }
    renderPage()
    await screen.findByText('12,345')

    expect(lines('Requests')).toEqual(['12,345', '67 errors'])
    expect(lines('Tokens')).toEqual(['1,234,567', '1,200,000 in · 34,567 out'])
    // The response says "0.01845210"; formatCost drops the padding zero.
    expect(lines('Cost')).toEqual(['$0.0184521', 'priced by the model catalog'])
    expect(lines('Error rate')).toEqual(['0.5%', '67 of 12,345'])
  })

  it('says "1 error" for a single error', async () => {
    totals = { errors: 1 }
    renderPage()

    expect(await screen.findByText('1 error')).toBeTruthy()
  })

  it.each([
    [0.05, '5.0%', false],
    [0.0625, '6.3%', true],
  ])('marks an error rate of %s only above 5%%', async (rate, text, high) => {
    totals = { error_rate: rate }
    renderPage()

    const value = await screen.findByText(text)

    expect(value.className.includes('text-amber-700')).toBe(high)
    expect(screen.queryByText('High') !== null).toBe(high)
  })
})

describe('UsagePage chart', () => {
  it('switches between cost and requests, and says so in the URL', async () => {
    renderPage()

    expect((await chart()).getAttribute('aria-label')).toMatch(/^Cost per day/)
    expect(metric('Cost').getAttribute('aria-pressed')).toBe('true')
    await waitFor(() => expect(bars()).toHaveLength(7))
    expect(screen.queryByRole('list')).toBeNull()

    fireEvent.click(metric('Requests'))

    expect(search()).toBe('?metric=requests')
    expect(action()).toBe('REPLACE')
    expect((await chart()).getAttribute('aria-label')).toMatch(/^Requests per/)
    // Six days succeeded and one failed.
    expect(bars()).toHaveLength(7)
    const legend = screen.getAllByRole('listitem')
    expect(legend.map((item) => item.textContent)).toEqual(['OK', 'Errors'])

    fireEvent.click(metric('Cost'))

    expect(search()).toBe('?metric=cost')
    expect((await chart()).getAttribute('aria-label')).toMatch(/^Cost per day/)
    expect(requests).toHaveLength(1)
  })

  it('reads the metric from the URL, ignoring an unknown one', async () => {
    renderPage('/usage?metric=requests')

    expect((await chart()).getAttribute('aria-label')).toMatch(/^Requests per/)
    cleanup()

    renderPage('/usage?metric=tokens')

    expect((await chart()).getAttribute('aria-label')).toMatch(/^Cost per day/)
  })

  it('keeps the metric when the range changes', async () => {
    renderPage('/usage?metric=requests')
    await shown(SEVEN_DAYS)

    fireEvent.click(button('30 days'))

    await shown(THIRTY_DAYS)
    expect(search()).toBe('?metric=requests&from=2026-11-14&to=2026-12-13')
  })
})

describe('UsagePage states', () => {
  it('shows card and chart skeletons on first load', async () => {
    renderPage()

    const loading = screen.getByText('Loading usage…')
    expect(loading.closest('[role="status"]')).toBeTruthy()
    for (const title of ['Requests', 'Tokens', 'Cost', 'Error rate']) {
      expect(card(title).querySelector('[data-slot="skeleton"]')).toBeTruthy()
    }
    expect(perDay().querySelector('[data-slot="skeleton"]')).toBeTruthy()
    await shown(SEVEN_DAYS)
    expect(screen.queryByText('Loading usage…')).toBeNull()
    expect(perDay().querySelector('[data-slot="skeleton"]')).toBeNull()
  })

  it('offers the Playground for an empty period, not a chart', async () => {
    totals = { requests: 0, input_tokens: 0, output_tokens: 0, cost: '0' }
    renderPage()

    const title = 'No requests in this period'
    expect(await within(perDay()).findByText(title)).toBeTruthy()
    expect(lines('Requests')).toEqual(['0', '0 errors'])
    expect(lines('Cost')[0]).toBe('$0.00')
    expect(screen.queryByRole('figure')).toBeNull()
    const link = screen.getByRole('link', { name: 'Open the Playground' })
    expect(link.getAttribute('href')).toBe('/playground')

    fireEvent.click(button('Last 30 days'))

    await waitFor(() => expect(requests.at(-1)).toEqual(query(THIRTY_DAYS)))
    expect(action()).toBe('REPLACE')
  })

  it('shows a 500 with Try again, which refetches', async () => {
    let failing = true
    serveUsage({ failing: () => failing })
    renderPage()

    expect(await screen.findByText('Boom.')).toBeTruthy()
    expect(screen.queryByRole('group', { name: 'Cost' })).toBeNull()
    expect(fromInput().disabled).toBe(false)
    expect(requests).toHaveLength(1)

    failing = false
    fireEvent.click(button('Try again'))

    await shown(SEVEN_DAYS)
    expect(requests).toEqual([query(SEVEN_DAYS), query(SEVEN_DAYS)])
    expect(screen.queryByText('Boom.')).toBeNull()
  })

  it('refetches on Refresh and says when it last did', async () => {
    const time = (date: Date) =>
      `updated ${new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' }).format(date)}`
    renderPage()
    expect(screen.getByRole('heading', { name: 'Usage' })).toBeTruthy()
    await screen.findByText(time(new Date(2026, 11, 13, 12, 0)))

    vi.setSystemTime(new Date(2026, 11, 13, 12, 5))
    fireEvent.click(button('Refresh'))

    await screen.findByText(time(new Date(2026, 11, 13, 12, 5)))
    expect(requests).toHaveLength(2)
  })
})

describe('UsagePage request filters', () => {
  it('reads them from the URL and writes them back', async () => {
    renderPage('/usage?status=error&page=3')
    const group = screen.getByRole('group', { name: 'Status' })
    const option = (name: string) => within(group).getByRole('button', { name })
    expect(option('Errors').getAttribute('aria-pressed')).toBe('true')

    fireEvent.click(option('OK'))

    expect(search()).toBe('?status=ok')
    expect(action()).toBe('REPLACE')

    fireEvent.click(button('Reset filters'))

    expect(search()).toBe('')
    await shown(SEVEN_DAYS)
  })
})

describe('UsagePage filter lists that fail to load', () => {
  // jsdom lacks what Radix uses to place the select list.
  beforeEach(() => {
    Element.prototype.scrollIntoView = vi.fn()
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe(): void {}
        unobserve(): void {}
        disconnect(): void {}
      },
    )
    gateway.keys = [apiKey({ name: 'billing', prefix: 'gw_abc' })]
    overrideHandlers(
      http.get(REQUESTS_URL, () =>
        HttpResponse.json({
          data: [requestItem({ alias: 'fast-chat' })],
          total: 1,
          limit: 25,
          offset: 0,
        }),
      ),
    )
  })

  const recent = () =>
    within(screen.getByRole('region', { name: 'Recent requests' }))
  const select = (name: string) =>
    recent().getByRole<HTMLButtonElement>('combobox', { name })

  function options(name: string) {
    fireEvent.keyDown(select(name), { key: 'ArrowDown' })
    const found = screen.getAllByRole('option')
    const labels = found.map((option) => option.textContent)
    fireEvent.keyDown(found[0], { key: 'Escape' })
    return labels
  }

  it.each([
    {
      name: 'Key',
      url: KEYS_URL,
      message: "Couldn't load keys",
      all: 'All keys',
      loaded: ['All keys', 'billing · gw_abc'],
    },
    {
      name: 'Model',
      url: CATALOG_URL,
      message: "Couldn't load models",
      all: 'All models',
      loaded: ['All models', 'smart-chat', 'fast-chat'],
    },
  ])(
    'says so under the $name select, keeps the table and can retry',
    async ({ name, url, message, all, loaded }) => {
      overrideHandlers(
        http.get(url, () => errorResponse(500, 'Boom.'), { once: true }),
      )
      renderPage()

      const alert = await recent().findByRole('alert')
      expect(alert.textContent).toContain(message)
      expect(await recent().findByText('Showing 1–1 of 1')).toBeTruthy()
      expect(select(name).disabled).toBe(false)
      expect(select(name).textContent).toBe(all)
      expect(options(name)).toEqual([all])

      fireEvent.click(within(alert).getByRole('button', { name: /^Retry/ }))

      await waitFor(() => expect(recent().queryByRole('alert')).toBeNull())
      await waitFor(() => expect(select(name).disabled).toBe(false))
      expect(options(name)).toEqual(loaded)
    },
  )
})

describe('UsagePage recent requests', () => {
  /** The query of every request-log request, in order. */
  let listed: Record<string, string>[]

  /** Serves `total` rows, a page at a time, named by their position. */
  function serveLog(total: number) {
    overrideHandlers(
      http.get(REQUESTS_URL, ({ request }) => {
        const query = Object.fromEntries(new URL(request.url).searchParams)
        listed.push(query)
        const limit = Number(query.limit)
        const offset = Number(query.offset)
        const count = Math.max(0, Math.min(limit, total - offset))
        const data = Array.from({ length: count }, (_, index) =>
          requestItem({
            id: `req-${offset + index + 1}`,
            alias: `model-${offset + index + 1}`,
          }),
        )
        return HttpResponse.json({ data, total, limit, offset })
      }),
    )
  }

  beforeEach(() => {
    listed = []
  })

  const recent = () =>
    within(screen.getByRole('region', { name: 'Recent requests' }))
  const rows = () => recent().getAllByRole('row').slice(1)

  it('shows each kind of request in its row', async () => {
    // The chart's size stub passes its callback nothing, which a tooltip cannot
    // take. This test needs no chart.
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe(): void {}
        unobserve(): void {}
        disconnect(): void {}
      },
    )
    const items = [
      requestItem({
        id: 'req-ok',
        cost: '0.00001568',
        input_tokens: 1234,
        output_tokens: 56,
        attempts_count: 2,
        final_deployment: 'fast-chat.qwen-flash',
      }),
      requestItem({
        id: 'req-failed',
        status_code: 502,
        error_type: 'upstream_error',
        error_message: 'All deployments failed.',
        final_deployment: null,
        provider: null,
        cost: '0.00000000',
        input_tokens: 0,
        output_tokens: 0,
        latency_ms: 3021,
        attempts_count: 3,
      }),
      requestItem({
        id: 'req-interrupted',
        stream: true,
        error_type: 'stream_interrupted',
      }),
      requestItem({ id: 'req-cancelled', stream: true, cancelled: true }),
    ]
    overrideHandlers(
      http.get(REQUESTS_URL, () =>
        HttpResponse.json({ data: items, total: 4, limit: 25, offset: 0 }),
      ),
    )
    renderPage()
    await recent().findByText('Showing 1–4 of 4')

    const cells = rows().map((row) => within(row).getAllByRole('cell'))
    const text = cells.map((row) => row.map((cell) => cell.textContent))
    const time = formatRequestTime(items[0].created_at)
    expect(text[0]).toEqual([
      time,
      'playground',
      'fast-chat',
      'fast-chat.qwen-flash',
      '200',
      '1,234 / 56',
      '$0.00001568',
      '842 ms',
      '2 · fallback',
    ])
    expect(text[1].slice(3)).toEqual([
      '—',
      '502',
      '0 / 0',
      '$0.00',
      '3.02 s',
      '3 · fallback',
    ])
    expect([text[2][4], text[3][4]]).toEqual(['Interrupted', 'Cancelled'])
    expect(recent().getAllByRole('img', { name: 'Streamed' })).toHaveLength(2)

    fireEvent.focus(within(cells[1][4]).getByText('502'))
    expect((await screen.findByRole('tooltip')).textContent).toBe(
      'upstream_error',
    )
  })

  it('sends the chosen key, model and status, from page 1', async () => {
    Element.prototype.scrollIntoView = vi.fn()
    const key = apiKey()
    gateway.keys = [key]
    serveLog(60)
    renderPage('/usage?page=2')
    await recent().findByText('Showing 26–50 of 60')
    const choose = async (select: string, option: string) => {
      const trigger = () =>
        screen.getByRole<HTMLButtonElement>('combobox', { name: select })
      await waitFor(() => expect(trigger().disabled).toBe(false))
      fireEvent.keyDown(trigger(), { key: 'ArrowDown' })
      fireEvent.keyDown(screen.getByRole('option', { name: option }), {
        key: 'Enter',
      })
    }

    await choose('Key', `${key.name} · ${key.prefix}`)

    expect(search()).toBe(`?key=${key.id}`)
    await choose('Model', CATALOG.data[1].name)
    fireEvent.click(recent().getByRole('button', { name: 'Errors' }))

    expect(search()).toBe(`?key=${key.id}&model=fast-chat&status=error`)
    await waitFor(() =>
      expect(listed.at(-1)).toEqual({
        ...SEVEN_DAYS,
        tz: browserTimeZone(),
        api_key_id: key.id,
        model: 'fast-chat',
        status: 'error',
        limit: '25',
        offset: '0',
      }),
    )
    await recent().findByText('Showing 1–25 of 60')
  })

  it('asks for 25 rows with the range and filters of the URL', async () => {
    serveLog(60)
    renderPage('/usage?model=fast-chat&status=error&page=2')

    await recent().findByText('Showing 26–50 of 60')

    expect(listed).toEqual([
      {
        ...SEVEN_DAYS,
        tz: browserTimeZone(),
        model: 'fast-chat',
        status: 'error',
        limit: '25',
        offset: '25',
      },
    ])
    expect(rows()).toHaveLength(25)
  })

  it('pages with Next and Prev, disabled at the ends', async () => {
    serveLog(1_030)
    renderPage()
    await recent().findByText('Showing 1–25 of 1,030')
    const prev = () => button('Prev') as HTMLButtonElement
    const next = () => button('Next') as HTMLButtonElement
    expect(prev().disabled).toBe(true)

    fireEvent.click(next())

    expect(search()).toBe('?page=2')
    await recent().findByText('Showing 26–50 of 1,030')
    expect(listed.at(-1)?.offset).toBe('25')
    expect(prev().disabled).toBe(false)

    fireEvent.click(prev())

    expect(search()).toBe('')
    await recent().findByText('Showing 1–25 of 1,030')
  })

  it('disables Next on the last page', async () => {
    serveLog(30)
    renderPage('/usage?page=2')

    await recent().findByText('Showing 26–30 of 30')

    expect((button('Next') as HTMLButtonElement).disabled).toBe(true)
  })

  it('replaces a page past the end with the last one', async () => {
    serveLog(30)
    renderPage('/usage?page=9')

    await recent().findByText('Showing 26–30 of 30')

    expect(search()).toBe('?page=2')
    expect(action()).toBe('REPLACE')
  })

  it('shows a skeleton on first load', async () => {
    serveLog(1)
    renderPage()

    expect(recent().getByRole('status').textContent).toBe('Loading…')
    await recent().findByText('model-1')
    expect(recent().queryByRole('status')).toBeNull()
  })

  it('keeps the rows, with an indicator, while refetching', async () => {
    serveLog(60)
    renderPage()
    await recent().findByText('model-1')

    fireEvent.click(button('Next'))

    expect(recent().getByText('model-1')).toBeTruthy()
    expect(recent().getByRole('status').textContent).toBe(
      'Refreshing requests…',
    )
    await recent().findByText('model-26')
    await waitFor(() => expect(recent().queryByRole('status')).toBeNull())
  })

  it('shows an error with a retry', async () => {
    overrideHandlers(
      http.get(REQUESTS_URL, () => errorResponse(500, 'Log broke.')),
    )
    renderPage()
    await recent().findByText('Log broke.')
    serveLog(1)

    fireEvent.click(recent().getByRole('button', { name: 'Try again' }))

    await recent().findByText('model-1')
    expect(recent().queryByText('Log broke.')).toBeNull()
  })

  it('says the period is empty when no filter is active', async () => {
    renderPage()

    expect(await recent().findByText('No requests in this period')).toBeTruthy()
    expect(recent().queryByRole('button', { name: /Reset/ })).toBeNull()
    expect(recent().queryByRole('button', { name: 'Next' })).toBeNull()
  })

  it('offers to reset filters that match nothing', async () => {
    const key = `key=${apiKey().id}`
    renderPage(`/usage?${key}&model=fast-chat&status=error`)
    await recent().findByText('No requests match these filters')
    const [, inEmptyState] = recent().getAllByRole('button', {
      name: 'Reset filters',
    })

    fireEvent.click(inEmptyState)

    expect(search()).toBe('')
    await recent().findByText('No requests in this period')
  })
})

describe('UsagePage request details', () => {
  const writeText = vi.fn<(text: string) => Promise<void>>()

  beforeEach(() => {
    writeText.mockReset().mockResolvedValue()
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText },
    })
    overrideHandlers(
      http.get(REQUESTS_URL, () =>
        HttpResponse.json({
          data: [requestItem()],
          total: 1,
          limit: 25,
          offset: 0,
        }),
      ),
    )
  })

  afterEach(() => {
    Reflect.deleteProperty(navigator, 'clipboard')
  })

  function serveDetail(overrides: Partial<Schema<'RequestDetail'>> = {}) {
    overrideHandlers(
      http.get(REQUEST_URL, () =>
        HttpResponse.json({ ...requestDetail(2), ...overrides }),
      ),
    )
  }

  const openPage = () => renderPage(`/usage?request=${REQUEST_ID}`)
  const sheet = () => screen.getByRole('dialog')
  const inSheet = () => within(sheet())
  const fact = (term: string) =>
    inSheet().queryByText(term, { selector: 'dt' })?.nextElementSibling
      ?.textContent

  it('opens the request named in the URL', async () => {
    serveDetail()
    openPage()

    await screen.findByRole('dialog', { name: 'fast-chat' })

    expect(sheet().textContent).toContain(
      formatDateTime(requestDetail().created_at),
    )
    expect(inSheet().getAllByText('200')).toHaveLength(1)
    expect(fact('Key')).toBe('playground · gw_aB3x01234')
    expect(fact('Served by')).toBe('fast-chat.qwen-flash')
    expect(fact('Vendor')).toBe('qwen')
    expect(fact('Provider')).toBe('kodikrouter')
    expect(fact('Stream')).toBe('No')
    expect(fact('Cancelled')).toBe('No')
    expect(fact('Input tokens')).toBe('1,234')
    expect(fact('Output tokens')).toBe('56')
    expect(fact('Cost')).toBe('$0.00001568')
    expect(fact('Latency')).toBe('842 ms')
    expect(fact('Time to first token')).toBeUndefined()
    expect(inSheet().getByText(REQUEST_ID)).toBeTruthy()
    expect(inSheet().getAllByRole('row')).toHaveLength(3)
    expect(inSheet().queryByRole('heading', { name: 'Error' })).toBeNull()
  })

  it('copies the request id', async () => {
    serveDetail()
    openPage()
    await screen.findByRole('dialog', { name: 'fast-chat' })

    fireEvent.click(inSheet().getByRole('button', { name: 'Copy request ID' }))

    expect(writeText).toHaveBeenCalledExactlyOnceWith(REQUEST_ID)
  })

  it('marks estimated token counts', async () => {
    serveDetail({ usage_estimated: true })
    openPage()
    await screen.findByRole('dialog', { name: 'fast-chat' })

    expect(fact('Input tokens')).toBe('≈1,234 estimated')
    expect(fact('Output tokens')).toBe('≈56 estimated')
  })

  it('shows the time to first token of a stream', async () => {
    serveDetail({ stream: true, ttft_ms: 90, cancelled: true })
    openPage()
    await screen.findByRole('dialog', { name: 'fast-chat' })

    expect(fact('Stream')).toBe('Yes')
    expect(fact('Cancelled')).toBe('Yes')
    expect(fact('Time to first token')).toBe('90 ms')
  })

  it('shows the whole error of a failure nothing served', async () => {
    const message = `All deployments failed. ${'detail '.repeat(100)}end`
    serveDetail({
      status_code: 502,
      final_deployment: null,
      provider: null,
      error_type: 'upstream_error',
      error_message: message,
    })
    openPage()
    await screen.findByRole('dialog', { name: 'fast-chat' })

    expect(inSheet().getByRole('heading', { name: 'Error' })).toBeTruthy()
    expect(inSheet().getByText('upstream_error')).toBeTruthy()
    expect(inSheet().getByText(message)).toBeTruthy()
    expect(fact('Served by')).toBe('—')
    expect(fact('Vendor')).toBe('—')
    expect(fact('Provider')).toBe('—')
    // Focus is on the sheet, so no tooltip pops up by itself.
    expect(document.activeElement).toBe(sheet())
    expect(screen.queryByRole('tooltip')).toBeNull()
  })

  it('opens from a row, and closing returns to it', async () => {
    serveDetail()
    renderPage('/usage?status=ok')
    const region = await screen.findByRole('region', {
      name: 'Recent requests',
    })
    const table = await within(region).findByRole('table')
    const [, row] = within(table).getAllByRole('row')

    row.focus()
    fireEvent.keyDown(row, { key: 'Enter' })

    expect(search()).toBe(`?status=ok&request=${REQUEST_ID}`)
    expect(action()).toBe('REPLACE')
    await screen.findByRole('dialog', { name: 'fast-chat' })
    const [, failed, served] = inSheet().getAllByRole('row')
    expect(within(failed).getByText('Injected')).toBeTruthy()
    expect(failed.textContent).toContain('http: status 503')
    expect(within(served).queryByText('Injected')).toBeNull()

    fireEvent.click(inSheet().getByRole('button', { name: 'Close' }))

    expect(search()).toBe('?status=ok')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await waitFor(() => expect(document.activeElement).toBe(row))
  })

  it('closes on Escape', async () => {
    serveDetail()
    openPage()
    await screen.findByRole('dialog', { name: 'fast-chat' })

    fireEvent.keyDown(sheet(), { key: 'Escape' })

    expect(search()).toBe('')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('shows a skeleton while loading', () => {
    overrideHandlers(
      http.get(REQUEST_URL, () => new Promise<Response>(() => {})),
    )
    openPage()

    expect(inSheet().getByRole('status').textContent).toBe('Loading…')
  })

  it('says when the request was not found', async () => {
    overrideHandlers(
      http.get(REQUEST_URL, () => errorResponse(404, 'Request not found')),
    )
    openPage()

    // The record is polled for before it is given up on.
    const text = 'This request was not found'
    expect(
      await screen.findByText(text, undefined, { timeout: 3000 }),
    ).toBeTruthy()
    expect(inSheet().queryByRole('button', { name: 'Try again' })).toBeNull()
  })

  it('offers to retry another error', async () => {
    overrideHandlers(
      http.get(REQUEST_URL, () => errorResponse(500, 'Detail broke.')),
    )
    openPage()
    await screen.findByText('Detail broke.')
    serveDetail()

    fireEvent.click(inSheet().getByRole('button', { name: 'Try again' }))

    expect(
      await screen.findByRole('dialog', { name: 'fast-chat' }),
    ).toBeTruthy()
  })

  it('ignores a request parameter that is not an ID', async () => {
    renderPage('/usage?request=abc')

    await shown(SEVEN_DAYS)
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})

describe('UsagePage provider error rates', () => {
  const stat = (
    key: string,
    attempts: number,
    failures: number,
  ): Schema<'ProviderStat'> => ({
    key,
    attempts,
    failures,
    error_rate: failures / attempts,
    avg_latency_ms: 640,
  })

  /** As the backend sends them: highest error rate first. */
  const STATS: Schema<'ProviderStats'> = {
    by_vendor: [stat('google', 40, 3), stat('qwen', 100, 1)],
    by_deployment: [
      stat('fast-chat.gemma', 40, 3),
      stat('fast-chat.qwen-flash', 100, 1),
    ],
  }

  const providers = () =>
    within(screen.getByRole('region', { name: 'Error rate per provider' }))
  const names = () =>
    providers()
      .getAllByRole('row')
      .slice(1)
      .map((row) => within(row).getAllByRole('cell')[0].textContent)
  const meters = () =>
    providers()
      .getAllByRole('meter')
      .map((meter) => [
        meter.getAttribute('aria-label'),
        meter.querySelector<HTMLElement>('[data-fill]')!.style.width,
      ])

  it('shows bars by vendor or deployment, with or without faults', async () => {
    const asked: string[] = []
    overrideHandlers(
      http.get(PROVIDERS_URL, ({ request }) => {
        const query = new URL(request.url).searchParams
        asked.push(query.get('include_injected')!)
        return HttpResponse.json(STATS)
      }),
    )
    renderPage()
    await providers().findByRole('table')

    expect(names()).toEqual(['google', 'qwen'])
    expect(meters()).toEqual([
      ['Error rate 7.5%', '7.5%'],
      ['Error rate 1.0%', '1%'],
    ])

    fireEvent.click(providers().getByRole('button', { name: 'By deployment' }))

    expect(names()).toEqual(['fast-chat.gemma', 'fast-chat.qwen-flash'])

    fireEvent.click(
      providers().getByRole('switch', { name: 'Include injected faults' }),
    )

    await waitFor(() => expect(asked).toEqual(['true', 'false']))
  })

  it('keeps an error to its own card', async () => {
    overrideHandlers(
      http.get(PROVIDERS_URL, () => errorResponse(500, 'Stats broke.')),
      http.get(REQUESTS_URL, () =>
        HttpResponse.json({
          data: [requestItem()],
          total: 1,
          limit: 25,
          offset: 0,
        }),
      ),
    )
    renderPage()

    await providers().findByText('Stats broke.')

    expect(providers().getByRole('button', { name: 'Try again' })).toBeTruthy()
    const recent = within(
      screen.getByRole('region', { name: 'Recent requests' }),
    )
    expect(await recent.findByText('playground')).toBeTruthy()
    expect(screen.getAllByRole('alert')).toHaveLength(1)
    await shown(SEVEN_DAYS)
  })

  it('asks for the range of the page', async () => {
    const asked: Record<string, string>[] = []
    overrideHandlers(
      http.get(PROVIDERS_URL, ({ request }) => {
        asked.push(Object.fromEntries(new URL(request.url).searchParams))
        return HttpResponse.json({ by_vendor: [], by_deployment: [] })
      }),
    )

    renderPage('/usage?from=2026-11-01&to=2026-11-05&model=fast-chat')

    await screen.findByRole('region', { name: 'Error rate per provider' })
    await waitFor(() =>
      expect(asked).toEqual([
        {
          from: '2026-11-01',
          to: '2026-11-05',
          tz: browserTimeZone(),
          include_injected: 'true',
        },
      ]),
    )
  })
})
