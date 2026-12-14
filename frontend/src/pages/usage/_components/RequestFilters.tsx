import { Button } from '@/ui/primitives/button'

import { hasFilters, NO_FILTERS, type Filters } from '../_hooks/useFilterParams'
import { KeyFilter } from './KeyFilter'
import { ModelFilter } from './ModelFilter'
import { StatusFilter } from './StatusFilter'

interface RequestFiltersProps {
  value: Filters
  /** Called with only the filters that change. */
  onChange: (changes: Filters) => void
}

export function RequestFilters({ value, onChange }: RequestFiltersProps) {
  const { apiKeyId, model, status } = value

  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
      <KeyFilter
        value={apiKeyId}
        onChange={(next) => onChange({ apiKeyId: next })}
      />
      <ModelFilter
        value={model}
        onChange={(next) => onChange({ model: next })}
      />
      <StatusFilter
        value={status}
        onChange={(next) => onChange({ status: next })}
      />
      {hasFilters(value) && (
        <Button variant="ghost" size="sm" onClick={() => onChange(NO_FILTERS)}>
          Reset filters
        </Button>
      )}
    </div>
  )
}
