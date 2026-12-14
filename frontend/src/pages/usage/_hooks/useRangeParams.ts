import { useSearchParams } from 'react-router'

import {
  isISODate,
  PRESETS,
  todayISO,
  validateRange,
  type DateRange,
} from '@/lib/dates'

function readRange(params: URLSearchParams, tz: string): DateRange {
  const from = params.get('from') ?? ''
  const to = params.get('to') ?? ''
  const valid =
    isISODate(from) &&
    isISODate(to) &&
    validateRange(from, to, todayISO(tz)) === null
  return valid ? { from, to } : PRESETS['7d'](tz)
}

/**
 * The range in `?from=&to=`, or the last 7 days if that is missing or invalid.
 * Choosing another range also returns to page 1.
 */
export function useRangeParams(tz: string) {
  const [params, setParams] = useSearchParams()

  function setRange(range: DateRange, options: { replace: boolean }) {
    setParams((current) => {
      const next = new URLSearchParams(current)
      const shown = readRange(current, tz)
      if (range.from !== shown.from || range.to !== shown.to) {
        next.delete('page')
      }
      next.set('from', range.from)
      next.set('to', range.to)
      return next
    }, options)
  }

  return [readRange(params, tz), setRange] as const
}
