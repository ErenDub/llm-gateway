import { InboxIcon } from 'lucide-react'

import { EmptyState } from '@/ui/EmptyState'
import { Button } from '@/ui/primitives/button'

interface RequestsEmptyProps {
  filtered: boolean
  onReset: () => void
}

export function RequestsEmpty({ filtered, onReset }: RequestsEmptyProps) {
  if (!filtered) {
    return (
      <EmptyState
        icon={InboxIcon}
        title="No requests in this period"
        description="Requests made through the gateway appear here."
      />
    )
  }
  return (
    <EmptyState
      icon={InboxIcon}
      title="No requests match these filters"
      description="Try other filters or a wider date range."
      action={
        <Button variant="outline" onClick={onReset}>
          Reset filters
        </Button>
      }
    />
  )
}
