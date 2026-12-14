import { useId } from 'react'

import { Button } from '@/ui/primitives/button'
import { Label } from '@/ui/primitives/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/ui/primitives/select'

/** Radix items cannot have an empty value, so "All" needs one of its own. */
const ALL = '__all__'

export interface FilterSelectProps {
  label: string
  allLabel: string
  options: { value: string; label: string }[]
  /** Undefined means all. */
  value: string | undefined
  /** Names a `value` that is not among the options. */
  missingLabel: string
  loading: boolean
  /** Set when the options could not be loaded. */
  loadError?: { message: string; onRetry: () => void }
  onChange: (value: string | undefined) => void
}

export function FilterSelect(props: FilterSelectProps) {
  const { label, allLabel, options, value, missingLabel, onChange } = props
  const { loadError } = props
  const id = useId()
  // Without an item of its own, a selected value would leave the trigger blank.
  const missing =
    value !== undefined && !options.some((option) => option.value === value)
  const items = missing ? [...options, { value, label: missingLabel }] : options

  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center gap-2">
        <Label htmlFor={id}>{label}</Label>
        <Select
          value={value ?? ALL}
          onValueChange={(next) => onChange(next === ALL ? undefined : next)}
          disabled={props.loading}
        >
          <SelectTrigger id={id} className="max-w-64">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>{allLabel}</SelectItem>
            {items.map((item) => (
              <SelectItem key={item.value} value={item.value}>
                {item.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      {loadError && (
        <p role="alert" className="text-xs text-destructive">
          {loadError.message}{' '}
          <Button
            variant="link"
            className="h-auto p-0 text-xs"
            aria-label={`Retry loading ${label.toLowerCase()} list`}
            onClick={loadError.onRetry}
          >
            Retry
          </Button>
        </p>
      )}
    </div>
  )
}
