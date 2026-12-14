import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { ErrorRateBar } from './ErrorRateBar'

function renderBar(rate: number) {
  render(<ErrorRateBar rate={rate} />)
  const meter = screen.getByRole('meter')
  const fill = meter.querySelector<HTMLElement>('[data-fill]')!
  return { meter, fill }
}

describe('ErrorRateBar', () => {
  it('shows the rate as a named meter, a width and text', () => {
    const { meter, fill } = renderBar(0.075)

    expect(meter.getAttribute('aria-label')).toBe('Error rate 7.5%')
    expect(meter.getAttribute('aria-valuenow')).toBe('7.5')
    expect(meter.getAttribute('aria-valuemin')).toBe('0')
    expect(meter.getAttribute('aria-valuemax')).toBe('100')
    expect(meter.textContent).toBe('7.5%')
    expect(fill.style.width).toBe('7.5%')
  })

  it.each([
    [0, 'bg-muted-foreground'],
    [0.05, 'bg-muted-foreground'],
    [0.0501, 'bg-destructive'],
    [1, 'bg-destructive'],
  ])('colours a rate of %s with %s', (rate, color) => {
    expect(renderBar(rate).fill.className).toContain(color)
  })
})
