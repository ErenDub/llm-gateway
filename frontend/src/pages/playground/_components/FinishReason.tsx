import { Badge } from '@/ui/primitives/badge'

export function FinishReason({ reason }: { reason: string | null | undefined }) {
  if (!reason) return null
  if (reason !== 'length') return <Badge variant="outline">{reason}</Badge>
  return (
    <Badge
      variant="outline"
      className="border-amber-500 bg-amber-500/10 text-amber-700 dark:text-amber-400"
    >
      Stopped at max tokens
    </Badge>
  )
}
