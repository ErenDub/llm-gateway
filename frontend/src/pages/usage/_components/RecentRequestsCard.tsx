import { useEffect } from 'react'

import { useRequests } from '@/api/queries'
import type { DateRange } from '@/lib/dates'
import { ErrorState } from '@/ui/ErrorState'
import { LoadingState } from '@/ui/LoadingState'
import {
  Card,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/ui/primitives/card'
import { Spinner } from '@/ui/Spinner'

import {
  hasFilters,
  NO_FILTERS,
  type Filters,
  type FilterParams,
} from '../_hooks/useFilterParams'
import { RequestFilters } from './RequestFilters'
import { RequestsEmpty } from './RequestsEmpty'
import { RequestsPagination } from './RequestsPagination'
import { RequestsTable } from './RequestsTable'

const PAGE_SIZE = 25

interface RecentRequestsCardProps {
  range: DateRange
  tz: string
  filters: FilterParams
  onFiltersChange: (changes: Filters) => void
  onPageChange: (page: number, options?: { replace: boolean }) => void
  onSelect: (id: string) => void
}

export function RecentRequestsCard(props: RecentRequestsCardProps) {
  const { range, tz, filters, onFiltersChange, onPageChange, onSelect } = props
  const { page, ...active } = filters
  const { data, error, ...query } = useRequests({
    ...range,
    ...active,
    tz,
    limit: PAGE_SIZE,
    offset: (page - 1) * PAGE_SIZE,
  })
  const lastPage = Math.max(1, Math.ceil((data?.total ?? 0) / PAGE_SIZE))
  // Such as an old link, once there are fewer requests than it expects.
  const pastEnd = !!data && !query.isPlaceholderData && page > lastPage

  useEffect(() => {
    if (pastEnd) onPageChange(lastPage, { replace: true })
  }, [pastEnd, lastPage, onPageChange])

  return (
    <Card role="region" aria-label="Recent requests">
      <CardHeader>
        <CardTitle>Recent requests</CardTitle>
        {data && query.isFetching && (
          <CardAction role="status">
            <Spinner className="size-4 text-muted-foreground" />
            <span className="sr-only">Refreshing requests…</span>
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        <RequestFilters value={filters} onChange={onFiltersChange} />
        {error && (
          <ErrorState error={error} onRetry={() => void query.refetch()} />
        )}
        {/* After a failed poll, the last rows stay under the error. */}
        {!error && (!data || pastEnd) && <LoadingState variant="table" />}
        {data && !pastEnd && data.total === 0 && (
          <RequestsEmpty
            filtered={hasFilters(filters)}
            onReset={() => onFiltersChange(NO_FILTERS)}
          />
        )}
        {data && !pastEnd && data.total > 0 && (
          <>
            <RequestsTable requests={data.data} onSelect={onSelect} />
            <RequestsPagination
              page={page}
              pageSize={PAGE_SIZE}
              offset={data.offset}
              count={data.data.length}
              total={data.total}
              onPageChange={onPageChange}
            />
          </>
        )}
      </CardContent>
    </Card>
  )
}
