import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { RequestDetail } from '@/api/client'

import { AttemptsList } from './AttemptsList'

type Attempt = RequestDetail['attempts'][number]

function attempt(overrides: Partial<Attempt> = {}): Attempt {
  return {
    attempt_no: 1,
    deployment: 'fast-chat.gemma',
    provider: 'kodikrouter',
    model_id: 'google/gemma-3-27b-it',
    status_code: null,
    error: null,
    latency_ms: 120,
    created_at: '2026-01-01T00:00:00Z',
    ...overrides,
  }
}

/** The one body row for an attempt, and the text of its cells. */
function renderRow(overrides: Partial<Attempt> = {}) {
  render(<AttemptsList attempts={[attempt(overrides)]} />)
  const [, row] = screen.getAllByRole('row')
  const cells = within(row).getAllByRole('cell')
  return { row, cells, text: cells.map((cell) => cell.textContent) }
}

describe('AttemptsList', () => {
  it('shows a successful attempt in green', () => {
    const { row, text } = renderRow()

    expect(text).toEqual([
      '1',
      'fast-chat.gemma',
      'google/gemma-3-27b-it',
      'OK',
      '120 ms',
    ])
    expect(row.className).toContain('text-emerald')
  })

  it.each([
    [{ status_code: 503, error: 'http: status 503' }, 'http: status 503'],
    [{ status_code: 429, error: null }, 'HTTP 429'],
    [{ error: 'timeout: read timed out' }, 'timeout: read timed out'],
  ])('shows the failure %j in red', (failure, status) => {
    const { row, cells } = renderRow(failure)

    expect(cells[3].textContent).toBe(status)
    expect(row.className).toContain('text-destructive')
    expect(screen.queryByText('Injected')).toBeNull()
  })

  it.each([
    ['http: injected: status 503', 'http: status 503'],
    ['timeout: injected: timeout', 'timeout: timeout'],
    ['injected: status 503', 'status 503'],
  ])('marks "%s" with a badge', (error, rest) => {
    const { cells } = renderRow({ error })

    const badge = within(cells[3]).getByText('Injected')
    expect(badge.dataset.slot).toBe('badge')
    expect(cells[3].textContent).toBe(`Injected${rest}`)
  })

  it('leaves "injected:" alone inside an upstream message', () => {
    const error = 'http: upstream said injected: no'

    const { cells } = renderRow({ error })

    expect(cells[3].textContent).toBe(error)
  })
})
