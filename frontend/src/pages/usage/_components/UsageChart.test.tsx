import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { Schema } from '@/api/client'
import { addDays, formatDayLabel, formatDayLong } from '@/lib/dates'
import { stubChartSize } from '@/test/chartSize'
import { stubReducedMotion } from '@/test/motion'

import { UsageChart } from './UsageChart'

type Bucket = Schema<'UsageBucket'>

function bucket(day: number, overrides: Partial<Bucket> = {}): Bucket {
  const date = addDays('2026-12-07', day)
  return {
    bucket: date,
    label: date,
    requests: 10,
    errors: 0,
    input_tokens: 0,
    output_tokens: 0,
    cost: '0.00001000',
    ...overrides,
  }
}

const days = (count: number) =>
  Array.from({ length: count }, (_, day) => bucket(day))

const figure = () => screen.getByRole('figure')
const bars = () =>
  Array.from(figure().querySelectorAll('.recharts-bar-rectangle path'))
const heights = () => bars().map((bar) => Number(bar.getAttribute('height')))
const colored = (color: string) =>
  bars().filter((bar) => bar.getAttribute('fill') === color)
const ticks = (axis: 'xAxis' | 'yAxis') =>
  Array.from(
    figure().querySelectorAll(`.recharts-${axis}-tick-labels text`),
    (tick) => tick.textContent,
  )

/** Recharts moves the tooltip with the arrow keys once the chart has focus. */
function hoverFirstDay() {
  const surface = figure().querySelector('svg.recharts-surface') as Element
  fireEvent.focus(surface)
}

const slanted = () =>
  figure().querySelector('.recharts-xAxis-tick-labels text[transform]') !== null

// Globals are restored by the motion helper, after it has unmounted the chart.
afterEach(() => vi.restoreAllMocks())

/** A chart that draws at once. The animation tests render their own. */
function renderChart(series: Bucket[], metric: 'cost' | 'requests') {
  return render(
    <UsageChart series={series} metric={metric} isAnimationActive={false} />,
  )
}

describe('UsageChart', () => {
  it.each([
    [280, true],
    [900, false],
  ])('slants the day labels when %i px is too narrow', async (width, tilt) => {
    stubChartSize(width)

    renderChart(days(7), 'cost')
    await act(async () => {})

    expect(ticks('xAxis')).toHaveLength(7)
    expect(slanted()).toBe(tilt)
  })

  it.each([
    ['cost', 'Cost per day from'],
    ['requests', 'Requests per day from'],
  ] as const)('summarizes the %s chart for screen readers', (metric, start) => {
    renderChart(days(7), metric)

    expect(figure().getAttribute('aria-label')).toBe(
      `${start} ${formatDayLabel('2026-12-07')} to ${formatDayLabel('2026-12-13')}`,
    )
  })

  it('labels every day up to 14 days', () => {
    renderChart(days(14), 'cost')

    expect(ticks('xAxis')).toEqual(
      days(14).map((day) => formatDayLabel(day.bucket)),
    )
  })

  it('labels fewer days in a longer range', () => {
    renderChart(days(90), 'cost')

    expect(ticks('xAxis').length).toBeGreaterThan(1)
    expect(ticks('xAxis').length).toBeLessThan(30)
  })

  it('draws one cost bar per day, in proportion, with dollar ticks', () => {
    const series = [
      bucket(0, { cost: '0.00001000' }),
      bucket(1, { cost: '0.00002000' }),
      bucket(2, { cost: '0.00000000', requests: 0 }),
    ]

    renderChart(series, 'cost')

    expect(bars()).toHaveLength(2)
    expect(heights()[1] / heights()[0]).toBeCloseTo(2)
    expect(ticks('yAxis').every((tick) => tick?.startsWith('$'))).toBe(true)
    expect(screen.queryByRole('list')).toBeNull()
  })

  // A legend that came and went would resize the plot on every switch.
  it('holds the space of the legend in cost mode, out of sight', () => {
    renderChart(days(7), 'cost')

    const legend = figure().querySelector('ul')
    expect(legend?.className).toContain('invisible')
    expect(legend?.getAttribute('aria-hidden')).toBe('true')
  })

  it('grows the bars into place', async () => {
    const tallest = () => Math.max(0, ...heights())
    const series = days(7)
    stubReducedMotion(true)
    render(<UsageChart series={series} metric="cost" />)
    const full = tallest()
    cleanup()
    stubReducedMotion(false)

    render(<UsageChart series={series} metric="cost" />)

    expect(tallest()).toBeLessThan(full)
    await waitFor(() => expect(tallest()).toBeCloseTo(full), { timeout: 3000 })
  })

  it('stacks errors on the successful requests, with a legend', () => {
    const series = [bucket(0, { errors: 4 }), bucket(1)]

    renderChart(series, 'requests')

    expect(colored('var(--chart-2)')).toHaveLength(2)
    expect(colored('var(--destructive)')).toHaveLength(1)
    const legend = screen.getAllByRole('listitem')
    expect(legend.map((item) => item.textContent)).toEqual(['OK', 'Errors'])
  })

  // Mounting new bars on a switch would blank the chart before they grow back.
  it('morphs the bars when the metric changes', async () => {
    stubReducedMotion(false)
    const series = days(7)
    const { rerender } = render(<UsageChart series={series} metric="cost" />)
    await waitFor(() => expect(heights()).toHaveLength(7))
    await new Promise((resolve) => setTimeout(resolve, 500))

    rerender(<UsageChart series={series} metric="requests" />)

    expect(heights()).toHaveLength(7)
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(heights()).toHaveLength(7)
    expect(Math.min(...heights())).toBeGreaterThan(0)
  })

  it('keeps a single error visible among many requests', () => {
    const series = [bucket(0, { requests: 100_000, errors: 1 })]

    renderChart(series, 'requests')

    const [error] = colored('var(--destructive)')
    expect(Number(error.getAttribute('height'))).toBeGreaterThanOrEqual(2)
  })

  it('shows the exact cost and the full date in the tooltip', async () => {
    const series = [bucket(0, { cost: '0.00001568' }), bucket(1)]
    renderChart(series, 'cost')

    hoverFirstDay()

    expect(await screen.findByText('$0.00001568')).toBeTruthy()
    expect(screen.getByText(formatDayLong('2026-12-07'))).toBeTruthy()
  })

  it.each([
    [{ requests: 1200, errors: 3 }, '1,200 requests · 3 errors'],
    [{ requests: 1, errors: 1 }, '1 request · 1 error'],
  ])('counts requests and errors in the tooltip', async (counts, text) => {
    renderChart([bucket(0, counts)], 'requests')

    hoverFirstDay()

    expect(await screen.findByText(text)).toBeTruthy()
    cleanup()
  })
})
