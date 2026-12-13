import { useQuery } from '@tanstack/react-query'
import { BoxIcon } from 'lucide-react'

import { apiFetch, type CatalogOut } from '@/api/client'
import { PageHeader } from '@/components/PageHeader'
import { EmptyState } from '@/components/states/EmptyState'
import { ErrorState } from '@/components/states/ErrorState'
import { LoadingState } from '@/components/states/LoadingState'

function AliasList() {
  const { data, error, isPending, refetch } = useQuery({
    queryKey: ['admin', 'catalog'],
    queryFn: async ({ signal }) =>
      (await apiFetch<CatalogOut>('/admin/catalog', { auth: 'admin', signal }))
        .data,
  })

  if (isPending) return <LoadingState label="Loading models…" />
  if (error) return <ErrorState error={error} onRetry={() => void refetch()} />
  if (data.data.length === 0) {
    return (
      <EmptyState
        icon={BoxIcon}
        title="No model aliases"
        description="Add an alias to the gateway's model catalog."
      />
    )
  }
  return (
    <ul className="list-inside list-disc">
      {data.data.map((alias) => (
        <li key={alias.name}>{alias.name}</li>
      ))}
    </ul>
  )
}

export function PlaygroundPage() {
  return (
    <>
      <PageHeader
        title="Playground"
        description="Send test prompts to a model alias and see the response."
      />
      <AliasList />
    </>
  )
}
