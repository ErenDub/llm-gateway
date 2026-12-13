import { ChartColumnIcon } from 'lucide-react'
import { Link } from 'react-router'

import type { Schema } from '@/api/client'
import { formatDayLong } from '@/lib/dates'
import { EmptyState } from '@/ui/EmptyState'
import { Button } from '@/ui/primitives/button'
import {
  Card,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/ui/primitives/card'
import { Skeleton } from '@/ui/primitives/skeleton'

import type { ChartMetric } from '../_hooks/useMetricParam'
import { ChartMetricToggle } from './ChartMetricToggle'
import { UsageChart } from './UsageChart'

interface DailyUsageCardProps {
  /** Absent while it loads. */
  usage?: Schema<'UsageResponse'>
  metric: ChartMetric
  onMetricChange: (metric: ChartMetric) => void
  onShowLast30Days: () => void
}

/** Every state is as tall as the chart, so nothing below it moves. */
function Body(props: Omit<DailyUsageCardProps, 'onMetricChange'>) {
  const { usage, metric, onShowLast30Days } = props

  if (!usage) return <Skeleton className="h-70 w-full" />
  if (usage.totals.requests > 0) {
    return <UsageChart series={usage.series} metric={metric} />
  }
  return (
    <div className="flex min-h-70 flex-col justify-center">
      <EmptyState
        icon={ChartColumnIcon}
        title="No requests in this period"
        description={`No requests between ${formatDayLong(usage.from)} and ${formatDayLong(usage.to)}.`}
        action={
          <div className="flex flex-wrap justify-center gap-2">
            <Button asChild>
              <Link to="/playground">Open the Playground</Link>
            </Button>
            <Button variant="outline" onClick={onShowLast30Days}>
              Last 30 days
            </Button>
          </div>
        }
      />
    </div>
  )
}

export function DailyUsageCard(props: DailyUsageCardProps) {
  const { metric, onMetricChange } = props

  return (
    <Card role="region" aria-label="Per day">
      <CardHeader>
        <CardTitle>Per day</CardTitle>
        <CardAction>
          <ChartMetricToggle value={metric} onChange={onMetricChange} />
        </CardAction>
      </CardHeader>
      <CardContent>
        <Body {...props} />
      </CardContent>
    </Card>
  )
}
