import { Button } from '@/ui/primitives/button'

import type { ChartMetric } from '../_hooks/useMetricParam'

const OPTIONS: { value: ChartMetric; label: string }[] = [
  { value: 'cost', label: 'Cost' },
  { value: 'requests', label: 'Requests' },
]

interface ChartMetricToggleProps {
  value: ChartMetric
  onChange: (value: ChartMetric) => void
}

export function ChartMetricToggle({ value, onChange }: ChartMetricToggleProps) {
  return (
    <div role="group" aria-label="Chart metric" className="flex gap-1">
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
