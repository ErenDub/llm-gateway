import { fireEvent, screen, within } from '@testing-library/react'
import {
  afterAll,
  afterEach,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from 'vitest'

import type { Schema } from '@/api/client'
import { formatDateTime } from '@/lib/format'
import { requestItem } from '@/test/handlers'
import { renderWithProviders } from '@/test/render'

import { RequestsTable } from './RequestsTable'

const onSelect = vi.fn<(id: string) => void>()
const TODAY = new Date(2026, 11, 13, 9, 4, 5).toISOString()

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
  onSelect.mockReset()
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date(2026, 11, 13, 12, 0))
})

afterEach(() => vi.useRealTimers())

function renderRow(overrides: Partial<Schema<'RequestItem'>> = {}) {
  const item = requestItem({ id: 'req-1', created_at: TODAY, ...overrides })
  renderWithProviders(<RequestsTable requests={[item]} onSelect={onSelect} />)
  const [, row] = screen.getAllByRole('row')
  const cells = within(row).getAllByRole('cell')
  return { row, cells, text: cells.map((cell) => cell.textContent) }
}

describe('RequestsTable', () => {
  it('has a heading for each column', () => {
    renderRow()

    const headings = screen.getAllByRole('columnheader')
    expect(headings.map((cell) => cell.textContent)).toEqual([
      'Time',
      'Key',
      'Model',
      'Served by',
      'Status',
      'Tokens (in / out)',
      'Cost',
      'Latency',
      'Attempts',
    ])
  })

  it('shows a request', () => {
    const { text } = renderRow({
      input_tokens: 1234,
      output_tokens: 56,
      cost: '0.00001568',
      latency_ms: 1842,
    })

    expect(text).toEqual([
      '09:04:05',
      'playground',
      'fast-chat',
      'fast-chat.gemma',
      '200',
      '1,234 / 56',
      '$0.00001568',
      '1.84 s',
      '1',
    ])
    expect(screen.queryByRole('img', { name: 'Streamed' })).toBeNull()
  })

  it('shows a dash when nothing served it', () => {
    const { cells } = renderRow({ final_deployment: null, status_code: 502 })

    expect(cells[3].textContent).toBe('—')
    expect(cells[4].textContent).toBe('502')
  })

  it('marks a streamed request', () => {
    const { cells } = renderRow({ stream: true })

    expect(within(cells[4]).getByRole('img', { name: 'Streamed' })).toBeTruthy()
  })

  it('highlights a fallback', () => {
    const { cells } = renderRow({ attempts_count: 3 })

    expect(cells[8].textContent).toBe('3 · fallback')
    expect(cells[8].querySelector('.text-amber-700')).not.toBeNull()
  })

  it('gives the exact time in a tooltip', async () => {
    const { cells } = renderRow()

    fireEvent.focus(within(cells[0]).getByText('09:04:05'))

    const tooltip = await screen.findByRole('tooltip')
    expect(tooltip.textContent).toBe(formatDateTime(TODAY))
  })

  it('selects a clicked row', () => {
    const { cells } = renderRow()

    fireEvent.click(cells[2])

    expect(onSelect).toHaveBeenCalledExactlyOnceWith('req-1')
  })

  it.each(['Enter', ' '])('selects a focused row on "%s"', (key) => {
    const { row } = renderRow()
    expect(row.tabIndex).toBe(0)

    // False means the default, such as scrolling on Space, was prevented.
    expect(fireEvent.keyDown(row, { key })).toBe(false)

    expect(onSelect).toHaveBeenCalledExactlyOnceWith('req-1')
  })

  it('ignores other keys, and keys pressed inside the row', () => {
    const { row, cells } = renderRow()

    fireEvent.keyDown(row, { key: 'a' })
    fireEvent.keyDown(within(cells[0]).getByText('09:04:05'), { key: 'Enter' })

    expect(onSelect).not.toHaveBeenCalled()
  })

  it('marks estimated token counts and explains them', async () => {
    const { cells } = renderRow({
      input_tokens: 1234,
      output_tokens: 56,
      usage_estimated: true,
      error_type: 'stream_interrupted',
    })

    expect(cells[4].textContent).toContain('Interrupted')
    expect(cells[5].textContent).toBe('≈1,234 / ≈56 estimated')

    fireEvent.focus(within(cells[5]).getByText('estimated'))

    const tooltip = await screen.findByRole('tooltip')
    expect(tooltip.textContent).toBe(
      'No usage from the upstream; tokens estimated with tiktoken',
    )
  })

  it('does not mark counts the upstream reported', () => {
    const { cells } = renderRow({ input_tokens: 1234, output_tokens: 56 })

    expect(cells[5].textContent).toBe('1,234 / 56')
  })
})
