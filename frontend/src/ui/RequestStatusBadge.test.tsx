import { fireEvent, render, screen } from '@testing-library/react'
import type { ComponentProps } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/ui/primitives/tooltip'

import { RequestStatusBadge } from './RequestStatusBadge'

type Props = ComponentProps<typeof RequestStatusBadge>

function renderBadge(overrides: Partial<Props> = {}) {
  const props = {
    statusCode: 200,
    errorType: null,
    cancelled: false,
    ...overrides,
  }
  const { container } = render(
    <TooltipProvider>
      <RequestStatusBadge {...props} />
    </TooltipProvider>,
  )
  // Not by data-slot: a tooltip trigger replaces the badge's own.
  return container.firstElementChild as HTMLElement
}

describe('RequestStatusBadge', () => {
  // jsdom has none, and an open tooltip measures its arrow with it.
  beforeEach(() =>
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    ),
  )
  afterEach(() => vi.unstubAllGlobals())

  it.each<[Partial<Props>, string, string]>([
    [{}, '200', 'text-emerald'],
    [{ statusCode: 201 }, '201', 'text-emerald'],
    [{ errorType: 'stream_interrupted' }, 'Interrupted', 'text-amber'],
    [{ statusCode: 404 }, '404', 'text-destructive'],
    [{ statusCode: 502 }, '502', 'text-destructive'],
    [{ cancelled: true }, 'Cancelled', 'text-muted-foreground'],
    [
      { cancelled: true, errorType: 'stream_interrupted' },
      'Cancelled',
      'text-muted-foreground',
    ],
  ])('shows %j as "%s"', (props, label, color) => {
    const badge = renderBadge(props)

    expect(badge.textContent).toBe(label)
    expect(badge.className).toContain(color)
  })

  it('puts the error code of a failure in a tooltip', async () => {
    const badge = renderBadge({ statusCode: 502, errorType: 'upstream_error' })
    expect(screen.queryByText('upstream_error')).toBeNull()

    fireEvent.focus(badge)

    const tooltip = await screen.findByRole('tooltip')
    expect(tooltip.textContent).toBe('upstream_error')
    expect(badge.tabIndex).toBe(0)
  })

  it('has no tooltip without an error code', () => {
    const badge = renderBadge({ statusCode: 500 })

    fireEvent.focus(badge)

    expect(screen.queryByRole('tooltip')).toBeNull()
    expect(badge.hasAttribute('tabindex')).toBe(false)
  })
})
