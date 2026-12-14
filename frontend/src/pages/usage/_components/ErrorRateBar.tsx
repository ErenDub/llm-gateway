import { formatPercent, HIGH_ERROR_RATE } from '@/lib/format'
import { cn } from '@/lib/utils'

/** `rate` is a fraction, from 0 to 1. */
export function ErrorRateBar({ rate }: { rate: number }) {
  const text = formatPercent(rate)
  const color =
    rate > HIGH_ERROR_RATE ? 'bg-destructive' : 'bg-muted-foreground'

  return (
    <div
      role="meter"
      aria-label={`Error rate ${text}`}
      aria-valuenow={Number((rate * 100).toFixed(1))}
      aria-valuemin={0}
      aria-valuemax={100}
      className="flex items-center gap-2"
    >
      <div className="h-1.5 w-20 overflow-hidden rounded-full bg-muted">
        <div
          data-fill
          className={cn('h-full', color)}
          style={{ width: `${rate * 100}%` }}
        />
      </div>
      <span className="tabular-nums">{text}</span>
    </div>
  )
}
