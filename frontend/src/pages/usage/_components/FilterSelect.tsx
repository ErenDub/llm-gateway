import { useId } from 'react'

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
  onChange: (value: string | undefined) => void
}

export function FilterSelect(props: FilterSelectProps) {
  const { label, allLabel, options, value, missingLabel, onChange } = props
  const id = useId()
  // Without an item of its own, a selected value would leave the trigger blank.
  const missing =
    value !== undefined && !options.some((option) => option.value === value)
  const items = missing ? [...options, { value, label: missingLabel }] : options

  return (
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
  )
}
