import { useQuery } from '@tanstack/react-query'
import { ChartColumnIcon } from 'lucide-react'

import { apiFetch, type UsageResponse } from '@/api/client'
import { PageHeader } from '@/components/PageHeader'
import { EmptyState } from '@/components/states/EmptyState'
import { ErrorState } from '@/components/states/ErrorState'
import { LoadingState } from '@/components/states/LoadingState'
import { formatTokens } from '@/lib/format'

function RequestCount() {
  const { data, error, isPending, refetch } = useQuery({
    queryKey: ['admin', 'usage'],
    queryFn: async ({ signal }) =>
      (await apiFetch<UsageResponse>('/admin/usage', { auth: 'admin', signal }))
        .data,
  })

  if (isPending) return <LoadingState label="Loading usage…" />
  if (error) return <ErrorState error={error} onRetry={() => void refetch()} />
  if (data.totals.requests === 0) {
    return (
      <EmptyState
        icon={ChartColumnIcon}
        title="No usage yet"
        description={`No requests between ${data.from} and ${data.to}.`}
      />
    )
  }
  return (
    <p>
      Requests from {data.from} to {data.to}:{' '}
      {formatTokens(data.totals.requests)}
    </p>
  )
}

export function UsagePage() {
  return (
    <>
      <PageHeader
        title="Usage"
        description="Track requests, tokens and cost over time."
      />
      <RequestCount />
    </>
  )
}
