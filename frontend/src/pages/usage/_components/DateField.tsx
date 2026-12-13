import { useId } from 'react'

import { Input } from '@/ui/primitives/input'
import { Label } from '@/ui/primitives/label'

interface DateFieldProps {
  label: string
  value: string
  onChange: (value: string) => void
  max: string
  invalid: boolean
  /** Describes the field while it is invalid. */
  errorId: string
}

export function DateField(props: DateFieldProps) {
  const { label, value, onChange, max, invalid, errorId } = props
  const id = useId()

  return (
    <div className="flex items-center gap-2">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        type="date"
        className="w-auto"
        max={max}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={invalid}
        aria-describedby={invalid ? errorId : undefined}
      />
    </div>
  )
}
