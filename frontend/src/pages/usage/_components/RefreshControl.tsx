import { RefreshCwIcon } from 'lucide-react'

import { Button } from '@/ui/primitives/button'
import { Spinner } from '@/ui/Spinner'

const timeFormat = new Intl.DateTimeFormat(undefined, {
  hour: '2-digit',
  minute: '2-digit',
})

interface RefreshControlProps {
  /** When the data on screen arrived, in ms; 0 if there is none yet. */
  updatedAt: number
  refreshing: boolean
  /** The data on screen is for the previous range. */
  updating: boolean
  onRefresh: () => void
}

export function RefreshControl(props: RefreshControlProps) {
  const { updatedAt, refreshing, updating, onRefresh } = props

  return (
    <div className="flex items-center gap-3">
      {/* A fixed slot, so the header does not move when its content changes. */}
      <span className="flex min-w-32 justify-end text-sm text-muted-foreground">
        {updating ? (
          <span role="status">
            <Spinner className="size-4" />
            <span className="sr-only">Updating…</span>
          </span>
        ) : (
          updatedAt > 0 && `updated ${timeFormat.format(updatedAt)}`
        )}
      </span>
      <Button variant="outline" onClick={onRefresh}>
        <RefreshCwIcon
          aria-hidden
          className={refreshing ? 'animate-spin' : undefined}
        />
        Refresh
      </Button>
    </div>
  )
}
