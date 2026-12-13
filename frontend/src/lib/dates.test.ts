import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  addDays,
  browserTimeZone,
  daysBetweenInclusive,
  formatDayLabel,
  formatDayLong,
  isISODate,
  PRESETS,
  todayISO,
  validateRange,
} from './dates'

const ORDER_MESSAGE = 'Start date must be before the end date'
const LENGTH_MESSAGE = 'Choose a range of at most 366 days'
const MISSING_MESSAGE = 'Enter a start and end date'

afterEach(() => vi.useRealTimers())

describe('browserTimeZone', () => {
  it('is the zone Intl resolves', () => {
    expect(browserTimeZone()).toBe(
      Intl.DateTimeFormat().resolvedOptions().timeZone,
    )
  })
})

describe('todayISO', () => {
  // Late on New Year's Eve in UTC.
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-12-31T23:30:00Z'))
  })

  it.each([
    ['UTC', '2026-12-31'],
    ['Asia/Tbilisi', '2027-01-01'],
    ['America/New_York', '2026-12-31'],
  ])('is the date in %s', (tz, expected) => {
    expect(todayISO(tz)).toBe(expected)
  })

  it('uses the local zone by default', () => {
    expect(todayISO()).toBe(todayISO(browserTimeZone()))
  })
})

describe('addDays', () => {
  it.each([
    ['2026-01-31', 1, '2026-02-01'],
    ['2026-03-01', -1, '2026-02-28'],
    ['2028-02-28', 1, '2028-02-29'],
    ['2026-12-31', 1, '2027-01-01'],
    ['2027-01-01', -1, '2026-12-31'],
    // Clocks change on these days in many zones.
    ['2026-03-08', 1, '2026-03-09'],
    ['2026-10-25', 1, '2026-10-26'],
    ['2026-05-05', 0, '2026-05-05'],
  ])('moves %s by %i to %s', (iso, days, expected) => {
    expect(addDays(iso, days)).toBe(expected)
  })
})

describe('daysBetweenInclusive', () => {
  it.each([
    ['2026-12-07', '2026-12-07', 1],
    ['2026-12-07', '2026-12-13', 7],
    ['2026-02-28', '2026-03-01', 2],
    ['2028-02-28', '2028-03-01', 3],
    ['2026-12-31', '2027-01-01', 2],
    ['2026-01-01', '2026-12-31', 365],
  ])('counts %s to %s as %i', (from, to, expected) => {
    expect(daysBetweenInclusive(from, to)).toBe(expected)
  })
})

describe('PRESETS', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2027-01-03T12:00:00Z'))
  })

  it.each([
    ['today', '2027-01-03', 1],
    ['7d', '2026-12-28', 7],
    ['30d', '2026-12-05', 30],
    ['90d', '2026-10-06', 90],
  ] as const)('%s starts on %s and ends today', (preset, from, days) => {
    const range = PRESETS[preset]('UTC')

    expect(range).toEqual({ from, to: '2027-01-03' })
    expect(daysBetweenInclusive(range.from, range.to)).toBe(days)
  })

  it('ends on today in the given zone', () => {
    vi.setSystemTime(new Date('2026-12-31T23:30:00Z'))

    expect(PRESETS.today('Asia/Tbilisi')).toEqual({
      from: '2027-01-01',
      to: '2027-01-01',
    })
  })
})

describe('validateRange', () => {
  it.each([
    ['2026-12-07', '2026-12-07'],
    ['2026-12-07', '2026-12-13'],
    // 366 days, the longest allowed.
    ['2026-01-01', '2027-01-01'],
  ])('accepts %s to %s', (from, to) => {
    expect(validateRange(from, to)).toBeNull()
  })

  it.each([
    ['2026-12-08', '2026-12-07', ORDER_MESSAGE],
    ['2026-01-01', '2027-01-02', LENGTH_MESSAGE],
    // A cleared date input has an empty value.
    ['', '2026-12-07', MISSING_MESSAGE],
    ['2026-12-07', '', MISSING_MESSAGE],
  ])('rejects "%s" to "%s"', (from, to, message) => {
    expect(validateRange(from, to)).toBe(message)
  })
})

describe('isISODate', () => {
  it.each(['2026-12-07', '2028-02-29'])('accepts %s', (text) => {
    expect(isISODate(text)).toBe(true)
  })

  it.each(['', 'today', '2026-12-7', '2026-13-01', '2026-02-30'])(
    'rejects "%s"',
    (text) => {
      expect(isISODate(text)).toBe(false)
    },
  )
})

describe('validateRange with today', () => {
  it('accepts a range that ends today', () => {
    expect(validateRange('2026-12-07', '2026-12-13', '2026-12-13')).toBeNull()
  })

  it('rejects a range that ends after today', () => {
    expect(validateRange('2026-12-07', '2026-12-14', '2026-12-13')).toBe(
      'Dates cannot be after today',
    )
  })
})

describe('day formatting', () => {
  it('labels a day for a chart axis', () => {
    expect(formatDayLabel('2026-12-07', 'en-US')).toBe('Dec 7')
  })

  it('spells a day out for a tooltip', () => {
    expect(formatDayLong('2026-12-07', 'en-US')).toBe('Mon, Dec 7, 2026')
  })

  it("follows the user's locale by default", () => {
    const expected = new Intl.DateTimeFormat(undefined, {
      month: 'short',
      day: 'numeric',
      timeZone: 'UTC',
    }).format(new Date('2026-12-07T00:00:00Z'))

    expect(formatDayLabel('2026-12-07')).toBe(expected)
  })

  it('returns text that is not a date unchanged', () => {
    expect(formatDayLabel('n/a')).toBe('n/a')
    expect(formatDayLong('')).toBe('')
  })
})
