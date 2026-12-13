import { formatDateTime } from './format'

/** The exact timestamp, for the tooltip next to a relative time. */
export { formatDateTime }

const relativeFormat = new Intl.RelativeTimeFormat('en-US')

// Largest first. A month is a twelfth of a 365-day year.
const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ['year', 31_536_000],
  ['month', 2_628_000],
  ['week', 604_800],
  ['day', 86_400],
  ['hour', 3_600],
  ['minute', 60],
]

/**
 * Format an ISO timestamp relative to now, e.g. "5 minutes ago" or "in 2 days".
 * Counts whole units only; anything under a minute is "just now". A missing or
 * unreadable value comes out as `formatDateTime` shows it.
 */
export function formatRelative(
  iso: string | null | undefined,
  now: Date = new Date(),
): string {
  const time = iso ? new Date(iso).getTime() : Number.NaN
  if (Number.isNaN(time)) return formatDateTime(iso)
  const seconds = (time - now.getTime()) / 1000
  const unit = UNITS.find(([, size]) => Math.abs(seconds) >= size)
  if (!unit) return 'just now'
  const [name, size] = unit
  return relativeFormat.format(Math.trunc(seconds / size), name)
}
