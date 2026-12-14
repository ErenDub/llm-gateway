import { Badge } from '@/ui/primitives/badge'
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from '@/ui/primitives/tooltip'

/** Marks token counts the gateway estimated, not reported by the upstream. */
export function EstimatedBadge() {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Badge variant="outline" tabIndex={0}>
          estimated
        </Badge>
      </TooltipTrigger>
      <TooltipContent>
        No usage from the upstream; tokens estimated with tiktoken
      </TooltipContent>
    </Tooltip>
  )
}
