import { useUsage } from '@/api/queries'
import { browserTimeZone, PRESETS } from '@/lib/dates'
import { ErrorState } from '@/ui/ErrorState'
import { PageHeader } from '@/ui/PageHeader'

import { DailyUsageCard } from './_components/DailyUsageCard'
import { DateRangeBar } from './_components/DateRangeBar'
import { RefreshControl } from './_components/RefreshControl'
import { UsageStats } from './_components/UsageStats'
import { useMetricParam } from './_hooks/useMetricParam'
import { useRangeParams } from './_hooks/useRangeParams'

export function UsagePage() {
  const tz = browserTimeZone()
  const [range, setRange] = useRangeParams(tz)
  const [metric, setMetric] = useMetricParam()
  const { data, error, ...usage } = useUsage({ ...range, tz })
  const refetch = () => void usage.refetch()

  return (
    <>
      <PageHeader
        title="Usage"
        description="Track requests, tokens and cost over time."
        action={
          <RefreshControl
            updatedAt={usage.dataUpdatedAt}
            refreshing={usage.isFetching}
            updating={usage.isPlaceholderData}
            onRefresh={refetch}
          />
        }
      />
      <DateRangeBar value={range} onChange={setRange} />
      <div className="flex flex-col gap-4">
        {error && <ErrorState error={error} onRetry={refetch} />}
        {/* After a failed poll, the last data stays under the error. */}
        {(data || !error) && (
          <>
            <UsageStats totals={data?.totals} />
            <DailyUsageCard
              usage={data}
              metric={metric}
              onMetricChange={setMetric}
              onShowLast30Days={() =>
                setRange(PRESETS['30d'](tz), { replace: true })
              }
            />
          </>
        )}
      </div>
      {/* Requests table and provider error rates. */}
      <div className="mt-8 flex flex-col gap-6" />
    </>
  )
}
