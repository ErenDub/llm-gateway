import { Button } from '@/components/ui/button'
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from '@/components/ui/tooltip'

interface SendButtonProps {
  blocker: string | null
  pending: boolean
}

export function SendButton({ blocker, pending }: SendButtonProps) {
  const label = pending ? 'Sending…' : 'Send'
  if (blocker === null) return <Button type="submit">{label}</Button>
  return (
    <Tooltip>
      {/* A disabled button gets no hover or focus, so the wrapper does. */}
      <TooltipTrigger asChild>
        <span tabIndex={0} className="inline-flex rounded-lg">
          <Button type="submit" disabled>
            {label}
          </Button>
        </span>
      </TooltipTrigger>
      <TooltipContent>{blocker}</TooltipContent>
    </Tooltip>
  )
}
