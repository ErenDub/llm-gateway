import type { Schema } from '@/api/client'
import { formatDayLong } from '@/lib/dates'
import { formatCost, formatTokens } from '@/lib/format'

import type { ChartMetric } from '../_hooks/useMetricParam'

interface ChartTooltipProps {
  metric: ChartMetric
  /** Both set by Recharts. */
  active?: boolean
  payload?: readonly { payload?: Schema<'UsageBucket'> }[]
}

function counted(count: number, noun: string): string {
  return `${formatTokens(count)} ${count === 1 ? noun : `${noun}s`}`
}

export function ChartTooltip({ metric, active, payload }: ChartTooltipProps) {
  const day = payload?.[0]?.payload
  if (!active || !day) return null

  return (
    <div className="rounded-lg border bg-popover px-3 py-2 text-sm text-popover-foreground shadow-md">
      <p className="text-muted-foreground">{formatDayLong(day.bucket)}</p>
      <p className="font-medium">
        {metric === 'cost'
          ? // The original string, so no digit is lost to a float.
            formatCost(day.cost)
          : `${counted(day.requests, 'request')} · ${counted(day.errors, 'error')}`}
      </p>
    </div>
  )
}
