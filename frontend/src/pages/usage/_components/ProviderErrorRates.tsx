import { ActivityIcon } from 'lucide-react'
import { useState } from 'react'

import { useProviderStats } from '@/api/queries'
import type { DateRange } from '@/lib/dates'
import { EmptyState } from '@/ui/EmptyState'
import { ErrorState } from '@/ui/ErrorState'
import { LoadingState } from '@/ui/LoadingState'
import { Card, CardContent, CardHeader, CardTitle } from '@/ui/primitives/card'

import { GroupingToggle, type Grouping } from './GroupingToggle'
import { InjectedFaultsSwitch } from './InjectedFaultsSwitch'
import { ProviderStatsTable } from './ProviderStatsTable'

interface ProviderErrorRatesProps {
  range: DateRange
  tz: string
}

export function ProviderErrorRates({ range, tz }: ProviderErrorRatesProps) {
  const [grouping, setGrouping] = useState<Grouping>('vendor')
  const [includeInjected, setIncludeInjected] = useState(true)
  const { data, error, refetch } = useProviderStats({
    ...range,
    tz,
    includeInjected,
  })
  const byVendor = grouping === 'vendor'
  const stats = byVendor ? data?.by_vendor : data?.by_deployment

  return (
    <Card role="region" aria-label="Error rate per provider">
      <CardHeader>
        <CardTitle>Error rate per provider</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <GroupingToggle value={grouping} onChange={setGrouping} />
          <InjectedFaultsSwitch
            checked={includeInjected}
            onChange={setIncludeInjected}
          />
        </div>
        {error && <ErrorState error={error} onRetry={() => void refetch()} />}
        {/* After a failed poll, the last table stays under the error. */}
        {!error && !stats && <LoadingState variant="table" />}
        {stats?.length === 0 && (
          <EmptyState
            icon={ActivityIcon}
            title="No upstream attempts in this period"
            description="Attempts appear once requests reach a provider."
          />
        )}
        {!!stats?.length && (
          <>
            <ProviderStatsTable
              heading={byVendor ? 'Provider' : 'Deployment'}
              stats={stats}
            />
            <p className="text-xs text-muted-foreground">
              Counted per upstream attempt, including fallback tries
            </p>
          </>
        )}
      </CardContent>
    </Card>
  )
}
