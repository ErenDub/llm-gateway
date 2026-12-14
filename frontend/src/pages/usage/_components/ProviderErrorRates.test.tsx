import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import {
  afterAll,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from 'vitest'

import type { Schema } from '@/api/client'
import { errorResponse, PROVIDERS_URL } from '@/test/handlers'
import { renderWithProviders } from '@/test/render'
import { overrideHandlers } from '@/test/server'

import { ProviderErrorRates } from './ProviderErrorRates'

const RANGE = { from: '2026-12-07', to: '2026-12-13' }
const NOTE = 'Counted per upstream attempt, including fallback tries'
const EMPTY = 'No upstream attempts in this period'

type Stat = Schema<'ProviderStat'>

const stat = (key: string, error_rate: number): Stat => ({
  key,
  attempts: 1200,
  failures: 90,
  error_rate,
  avg_latency_ms: 1842,
})

/** Deliberately not alphabetical: the backend's order must be kept. */
const STATS = {
  by_vendor: [stat('qwen', 0.075), stat('google', 0.01)],
  by_deployment: [stat('fast-chat.qwen-flash', 0.075)],
}

let queries: Record<string, string>[]

function serve(stats: Schema<'ProviderStats'> = STATS) {
  overrideHandlers(
    http.get(PROVIDERS_URL, ({ request }) => {
      queries.push(Object.fromEntries(new URL(request.url).searchParams))
      return HttpResponse.json(stats)
    }),
  )
}

// jsdom lacks what Radix uses to place a tooltip.
beforeAll(() => {
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    },
  )
})

afterAll(() => vi.unstubAllGlobals())

beforeEach(() => {
  queries = []
  serve()
})

function renderCard() {
  renderWithProviders(<ProviderErrorRates range={RANGE} tz="UTC" />)
}

const headings = () =>
  screen.getAllByRole('columnheader').map((cell) => cell.textContent)
const rows = () =>
  screen
    .getAllByRole('row')
    .slice(1)
    .map((row) =>
      within(row)
        .getAllByRole('cell')
        .map((cell) => cell.textContent),
    )
const grouping = (name: string) =>
  within(screen.getByRole('group', { name: 'Group by' })).getByRole('button', {
    name,
  })
const injected = () =>
  screen.getByRole('switch', { name: 'Include injected faults' })

describe('ProviderErrorRates', () => {
  it('shows a row per vendor, in the order sent', async () => {
    renderCard()
    await screen.findByRole('table')

    expect(headings()).toEqual([
      'Provider',
      'Attempts',
      'Failures',
      'Error rate',
      'Avg latency',
    ])
    expect(rows()).toEqual([
      ['qwen', '1,200', '90', '7.5%', '1.84 s'],
      ['google', '1,200', '90', '1.0%', '1.84 s'],
    ])
    expect(screen.getByText(NOTE)).toBeTruthy()
    expect(grouping('By vendor').getAttribute('aria-pressed')).toBe('true')
    expect(queries).toEqual([{ ...RANGE, tz: 'UTC', include_injected: 'true' }])
  })

  it('switches to deployments without another request', async () => {
    renderCard()
    await screen.findByRole('table')

    fireEvent.click(grouping('By deployment'))

    expect(headings()[0]).toBe('Deployment')
    expect(rows().map(([name]) => name)).toEqual(['fast-chat.qwen-flash'])
    expect(queries).toHaveLength(1)
  })

  it('can leave out injected faults', async () => {
    renderCard()
    await screen.findByRole('table')
    expect(injected().getAttribute('aria-checked')).toBe('true')

    fireEvent.click(injected())

    expect(injected().getAttribute('aria-checked')).toBe('false')
    await waitFor(() => expect(queries).toHaveLength(2))
    expect(queries[1].include_injected).toBe('false')
  })

  it('explains injected faults in a tooltip', async () => {
    renderCard()

    fireEvent.focus(
      screen.getByRole('button', { name: 'About injected faults' }),
    )

    expect((await screen.findByRole('tooltip')).textContent).toBe(
      'Faults injected through /admin/faults for demos. Turn off to see real upstream failures only.',
    )
  })

  it('shows a skeleton on first load', async () => {
    renderCard()

    expect(screen.getByRole('status').textContent).toBe('Loading…')
    await screen.findByRole('table')
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('shows an error with a retry', async () => {
    overrideHandlers(
      http.get(PROVIDERS_URL, () => errorResponse(500, 'Stats broke.')),
    )
    renderCard()
    await screen.findByText('Stats broke.')
    serve()

    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))

    expect(await screen.findByRole('table')).toBeTruthy()
    expect(screen.queryByText('Stats broke.')).toBeNull()
  })

  it('says when there were no attempts, keeping the controls', async () => {
    serve({ by_vendor: [], by_deployment: [] })
    renderCard()

    expect(await screen.findByText(EMPTY)).toBeTruthy()
    expect(screen.queryByRole('table')).toBeNull()
    expect(injected()).toBeTruthy()
  })
})
