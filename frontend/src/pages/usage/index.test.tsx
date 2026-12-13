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
import { stubChartSize } from '@/test/chartSize'
import { errorResponse } from '@/test/handlers'
import { stubReducedMotion } from '@/test/motion'
import { renderWithProviders } from '@/test/render'
import { overrideHandlers } from '@/test/server'

import { UsagePage } from '.'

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
  // Bars are counted straight after a switch, so they must not animate.
  stubReducedMotion(true)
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

    expect(await screen.findByText('No requests in this period')).toBeTruthy()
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
