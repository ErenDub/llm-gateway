import { Button } from '@/ui/primitives/button'

import type { KeyFilter } from '@/lib/keys/filter'

const OPTIONS: { value: KeyFilter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'active', label: 'Active' },
  { value: 'revoked', label: 'Revoked' },
]

interface KeyStatusFilterProps {
  value: KeyFilter
  onChange: (value: KeyFilter) => void
}

export function KeyStatusFilter({ value, onChange }: KeyStatusFilterProps) {
  return (
    <div role="group" aria-label="Filter by status" className="flex gap-1">
      {OPTIONS.map((option) => (
        <Button
          key={option.value}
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
