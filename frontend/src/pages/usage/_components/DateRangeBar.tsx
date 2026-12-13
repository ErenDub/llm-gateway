import { useState } from 'react'

import {
  browserTimeZone,
  PRESETS,
  todayISO,
  validateRange,
  type DateRange,
} from '@/lib/dates'
import { Button } from '@/ui/primitives/button'

import { DateField } from './DateField'

const OPTIONS: { preset: keyof typeof PRESETS; label: string }[] = [
  { preset: 'today', label: 'Today' },
  { preset: '7d', label: '7 days' },
  { preset: '30d', label: '30 days' },
  { preset: '90d', label: '90 days' },
]

const ERROR_ID = 'usage-range-error'

interface DateRangeBarProps {
  value: DateRange
  /** Only ever called with a valid range. `replace` is set for presets. */
  onChange: (range: DateRange, options: { replace: boolean }) => void
}

const sameRange = (a: DateRange, b: DateRange) =>
  a.from === b.from && a.to === b.to

export function DateRangeBar({ value, onChange }: DateRangeBarProps) {
  const tz = browserTimeZone()
  const today = todayISO(tz)
  // The inputs may hold a range that `value` must not take.
  const [draft, setDraft] = useState(value)
  const [seen, setSeen] = useState(value)
  if (!sameRange(seen, value)) {
    setSeen(value)
    setDraft(value)
  }
  const error = validateRange(draft.from, draft.to, today)

  function choosePreset(range: DateRange) {
    setDraft(range)
    onChange(range, { replace: true })
  }

  function edit(range: DateRange) {
    setDraft(range)
    if (validateRange(range.from, range.to, today) === null) {
      onChange(range, { replace: false })
    }
  }

  const fieldProps = {
    max: today,
    invalid: error !== null,
    errorId: ERROR_ID,
  }

  return (
    <div className="mb-6 flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
        <div role="group" aria-label="Date range" className="flex gap-1">
          {OPTIONS.map(({ preset, label }) => {
            const range = PRESETS[preset](tz)
            const active = sameRange(range, value)
            return (
              <Button
                key={preset}
                variant={active ? 'secondary' : 'ghost'}
                size="sm"
                aria-pressed={active}
                onClick={() => choosePreset(range)}
              >
                {label}
              </Button>
            )
          })}
        </div>
        <DateField
          {...fieldProps}
          label="From"
          value={draft.from}
          onChange={(from) => edit({ ...draft, from })}
        />
        <DateField
          {...fieldProps}
          label="To"
          value={draft.to}
          onChange={(to) => edit({ ...draft, to })}
        />
        <p className="text-sm text-muted-foreground">Times in {tz}</p>
      </div>
      {error && (
        <p id={ERROR_ID} role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
    </div>
  )
}
