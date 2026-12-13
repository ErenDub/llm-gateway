/**
 * Calendar days as "YYYY-MM-DD" strings. Day arithmetic and formatting run in
 * UTC, where every day is 24 hours; a time zone only decides what "today" is.
 */

const DAY_MS = 86_400_000
const MAX_RANGE_DAYS = 366

export interface DateRange {
  from: string
  to: string
}

export function browserTimeZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone
}

/** Today in `tz`, or in the local zone without one. */
export function todayISO(tz?: string): string {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: tz,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date())
  const part = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((item) => item.type === type)?.value
  return `${part('year')}-${part('month')}-${part('day')}`
}

/** UTC midnight of the day; NaN if the text is not a date. */
function toTime(iso: string): number {
  return Date.parse(`${iso}T00:00:00Z`)
}

/** A real calendar day written as "YYYY-MM-DD". */
export function isISODate(text: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text) || Number.isNaN(toTime(text))) {
    return false
  }
  // Date rolls a day like February 30 over into the next month.
  return addDays(text, 0) === text
}

export function addDays(iso: string, n: number): string {
  return new Date(toTime(iso) + n * DAY_MS).toISOString().slice(0, 10)
}

/** Counts both ends, so a single day is 1. */
export function daysBetweenInclusive(from: string, to: string): number {
  return (toTime(to) - toTime(from)) / DAY_MS + 1
}

function lastDays(count: number) {
  return (tz?: string): DateRange => {
    const to = todayISO(tz)
    return { from: addDays(to, 1 - count), to }
  }
}

/** Each preset is a function, so "today" is read when it is used. */
export const PRESETS = {
  today: lastDays(1),
  '7d': lastDays(7),
  '30d': lastDays(30),
  '90d': lastDays(90),
}

/**
 * Why the range cannot be queried, or null if it can. With `today`, a range
 * that ends after it is refused too.
 */
export function validateRange(
  from: string,
  to: string,
  today?: string,
): string | null {
  const days = daysBetweenInclusive(from, to)
  if (Number.isNaN(days)) return 'Enter a start and end date'
  if (days < 1) return 'Start date must be before the end date'
  if (days > MAX_RANGE_DAYS) {
    return `Choose a range of at most ${MAX_RANGE_DAYS} days`
  }
  if (today !== undefined && to > today) return 'Dates cannot be after today'
  return null
}

function formatDay(
  iso: string,
  locale: string | undefined,
  options: Intl.DateTimeFormatOptions,
): string {
  const time = toTime(iso)
  if (Number.isNaN(time)) return iso
  const format = new Intl.DateTimeFormat(locale, {
    ...options,
    timeZone: 'UTC',
  })
  return format.format(time)
}

/** For chart axes, e.g. "Dec 7". The locale defaults to the user's. */
export function formatDayLabel(iso: string, locale?: string): string {
  return formatDay(iso, locale, { month: 'short', day: 'numeric' })
}

/** For tooltips, e.g. "Mon, Dec 7, 2026". The locale defaults to the user's. */
export function formatDayLong(iso: string, locale?: string): string {
  return formatDay(iso, locale, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  })
}
