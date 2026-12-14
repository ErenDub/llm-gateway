import { Badge } from '@/ui/primitives/badge'
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from '@/ui/primitives/tooltip'

interface RequestStatusBadgeProps {
  statusCode: number
  /** The gateway's error code, if the request had one. */
  errorType: string | null
  cancelled: boolean
}

const GREEN =
  'border-emerald-600 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
const AMBER =
  'border-amber-500 bg-amber-500/10 text-amber-700 dark:text-amber-400'

/** A broken stream keeps its 200, so the error type is what tells it apart. */
function appearance(props: RequestStatusBadgeProps) {
  const { statusCode, errorType, cancelled } = props
  if (cancelled) {
    return { label: 'Cancelled', className: 'bg-muted text-muted-foreground' }
  }
  if (statusCode === 200 && errorType === 'stream_interrupted') {
    return { label: 'Interrupted', className: AMBER }
  }
  return { label: String(statusCode), className: GREEN }
}

export function RequestStatusBadge(props: RequestStatusBadgeProps) {
  const { statusCode, errorType, cancelled } = props
  if (cancelled || statusCode < 400) {
    const { label, className } = appearance(props)
    return (
      <Badge variant="outline" className={className}>
        {label}
      </Badge>
    )
  }
  if (errorType === null) {
    return <Badge variant="destructive">{statusCode}</Badge>
  }
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Badge variant="destructive" tabIndex={0}>
          {statusCode}
        </Badge>
      </TooltipTrigger>
      <TooltipContent>{errorType}</TooltipContent>
    </Tooltip>
  )
}
