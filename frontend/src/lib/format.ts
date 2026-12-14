const EMPTY = '—'

const integerFormat = new Intl.NumberFormat('en-US')
const dateTimeFormat = new Intl.DateTimeFormat('en-US', {
  dateStyle: 'medium',
  timeStyle: 'medium',
})

/**
 * Format a decimal cost string from the API as dollars.
 *
 * Rule: every significant digit is kept (the API sends 8 decimals), trailing
 * zeros are dropped down to a minimum of 2 decimals, and thousands are grouped:
 * "0.00001568" -> "$0.00001568", "12.50000000" -> "$12.50", "0.00000000" -> "$0.00".
 * Anything that is not a plain non-negative decimal is returned unchanged.
 *
 * Works on the digits only, so money never goes through a float.
 */
export function formatCost(cost: string): string {
  const match = /^(\d+)(?:\.(\d+))?$/.exec(cost)
  if (!match) return cost
  const [, whole, fraction = ''] = match
  const grouped = whole.replace(/\B(?=(\d{3})+$)/g, ',')
  // Drop padding zeros but always keep cents.
  const decimals = fraction.replace(/0+$/, '').padEnd(2, '0')
  return `$${grouped}.${decimals}`
}

/** A grouped integer, marked with "≈" if it is only an estimate. */
export function formatTokens(tokens: number, estimated = false): string {
  const text = integerFormat.format(tokens)
  return estimated ? `≈${text}` : text
}

/** Format an ISO timestamp in the browser's local time zone. */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return EMPTY
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? iso : dateTimeFormat.format(date)
}

const clockFormat = new Intl.DateTimeFormat('en-US', {
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hourCycle: 'h23',
})

/** The local time, with the date too unless it is today. */
export function formatRequestTime(iso: string, now: Date = new Date()): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const time = clockFormat.format(date)
  if (date.toDateString() === now.toDateString()) return time
  const day = new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    year: date.getFullYear() === now.getFullYear() ? undefined : 'numeric',
  })
  return `${day.format(date)}, ${time}`
}

/** An error rate above this is worth a warning. */
export const HIGH_ERROR_RATE = 0.05

/** A fraction as a percentage with one decimal: 0.075 -> "7.5%". */
export function formatPercent(rate: number): string {
  return `${(rate * 100).toFixed(1)}%`
}

export function formatMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return EMPTY
  if (ms < 1000) return `${Math.round(ms)} ms`
  return `${(ms / 1000).toFixed(2)} s`
}
