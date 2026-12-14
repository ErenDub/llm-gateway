import type { RequestStatus } from '@/api/queries'
import { Button } from '@/ui/primitives/button'

const OPTIONS: { value: RequestStatus | undefined; label: string }[] = [
  { value: undefined, label: 'All' },
  { value: 'ok', label: 'OK' },
  { value: 'error', label: 'Errors' },
]

interface StatusFilterProps {
  value: RequestStatus | undefined
  onChange: (value: RequestStatus | undefined) => void
}

export function StatusFilter({ value, onChange }: StatusFilterProps) {
  return (
    <div role="group" aria-label="Status" className="flex gap-1">
      {OPTIONS.map((option) => (
        <Button
          key={option.label}
          variant={option.value === value ? 'secondary' : 'ghost'}
          size="sm"
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </Button>
      ))}
    </div>
  )
}
