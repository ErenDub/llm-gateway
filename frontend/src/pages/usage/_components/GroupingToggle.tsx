import { Button } from '@/ui/primitives/button'

export type Grouping = 'vendor' | 'deployment'

const OPTIONS: { value: Grouping; label: string }[] = [
  { value: 'vendor', label: 'By vendor' },
  { value: 'deployment', label: 'By deployment' },
]

interface GroupingToggleProps {
  value: Grouping
  onChange: (value: Grouping) => void
}

export function GroupingToggle({ value, onChange }: GroupingToggleProps) {
  return (
    <div role="group" aria-label="Group by" className="flex gap-1">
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
