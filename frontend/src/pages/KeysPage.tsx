import { useQuery } from '@tanstack/react-query'
import { KeyRoundIcon } from 'lucide-react'

import { apiFetch, type ApiKeyList } from '@/api/client'
import { PageHeader } from '@/components/PageHeader'
import { EmptyState } from '@/components/states/EmptyState'
import { ErrorState } from '@/components/states/ErrorState'
import { LoadingState } from '@/components/states/LoadingState'

function KeyCount() {
  const { data, error, isPending, refetch } = useQuery({
    queryKey: ['admin', 'keys'],
    queryFn: async ({ signal }) =>
      (await apiFetch<ApiKeyList>('/admin/keys', { auth: 'admin', signal }))
        .data,
  })

  if (isPending) return <LoadingState variant="table" rows={3} />
  if (error) return <ErrorState error={error} onRetry={() => void refetch()} />
  if (data.data.length === 0) {
    return (
      <EmptyState
        icon={KeyRoundIcon}
        title="No API keys yet"
        description="Keys let applications call the gateway."
      />
    )
  }
  return <p>API keys: {data.data.length}</p>
}

export function KeysPage() {
  return (
    <>
      <PageHeader
        title="API keys"
        description="Create, review and revoke the keys that applications use."
      />
      <KeyCount />
    </>
  )
}
