import { describe, expect, it } from 'vitest'

import { formatCost } from './format'

describe('formatCost', () => {
  it.each([
    ['0.00001568', '$0.00001568'],
    ['0.00000001', '$0.00000001'],
    ['12.50000000', '$12.50'],
    ['0.00000000', '$0.00'],
    ['3', '$3.00'],
    ['1234567.00000001', '$1,234,567.00000001'],
  ])('formats %s as %s', (cost, expected) => {
    expect(formatCost(cost)).toBe(expected)
  })

  // A float holds about 17 significant digits, so converting would change these.
  it('keeps every digit of a value too precise for a float', () => {
    expect(formatCost('12345678901234567.12345678')).toBe(
      '$12,345,678,901,234,567.12345678',
    )
  })

  it('returns text it does not understand unchanged', () => {
    expect(formatCost('n/a')).toBe('n/a')
  })
})
