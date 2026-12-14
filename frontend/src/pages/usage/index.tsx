import { useUsage } from '@/api/queries'
import { browserTimeZone, PRESETS } from '@/lib/dates'
import { ErrorState } from '@/ui/ErrorState'
import { PageHeader } from '@/ui/PageHeader'

import { DailyUsageCard } from './_components/DailyUsageCard'
import { DateRangeBar } from './_components/DateRangeBar'
import { ProviderErrorRates } from './_components/ProviderErrorRates'
import { RefreshControl } from './_components/RefreshControl'
import { RequestDetailSheet } from './_components/RequestDetailSheet'
import { RecentRequestsCard } from './_components/RecentRequestsCard'
import { UsageStats } from './_components/UsageStats'
import { useFilterParams } from './_hooks/useFilterParams'
import { useMetricParam } from './_hooks/useMetricParam'
import { useRangeParams } from './_hooks/useRangeParams'
import { useRequestParam } from './_hooks/useRequestParam'

export function UsagePage() {
  const tz = browserTimeZone()
  const [range, setRange] = useRangeParams(tz)
  const [metric, setMetric] = useMetricParam()
  const [filters, { setFilters, setPage }] = useFilterParams()
  const [requestId, setRequestId] = useRequestParam()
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
      {/* Side by side only where the request table still has room. */}
      <div className="mt-8 grid grid-cols-1 items-start gap-6 min-[1800px]:grid-cols-[minmax(0,1fr)_34rem]">
        <RecentRequestsCard
          range={range}
          tz={tz}
          filters={filters}
          onFiltersChange={setFilters}
          onPageChange={setPage}
          onSelect={setRequestId}
        />
        <ProviderErrorRates range={range} tz={tz} />
      </div>
      <RequestDetailSheet
        requestId={requestId}
        onClose={() => setRequestId(null)}
      />
    </>
  )
}
