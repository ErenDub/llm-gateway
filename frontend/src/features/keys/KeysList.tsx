import { KeyRoundIcon } from 'lucide-react'

import { useApiKeys } from '@/api/queries'
import { EmptyState } from '@/components/states/EmptyState'
import { ErrorState } from '@/components/states/ErrorState'
import { LoadingState } from '@/components/states/LoadingState'

import { CreateKeyButton } from './CreateKeyButton'
import { FilteredKeys } from './FilteredKeys'

/** The key table and everything shown in its place. */
export function KeysList({ onCreate }: { onCreate: () => void }) {
  const { data, error, isPending, refetch } = useApiKeys()

  if (isPending) return <LoadingState variant="table" />
  if (error) return <ErrorState error={error} onRetry={() => void refetch()} />
  if (data.data.length === 0) {
    return (
      <EmptyState
        icon={KeyRoundIcon}
        title="No API keys yet"
        description="Create a key so an application can call the gateway, or run make seed."
        action={<CreateKeyButton onClick={onCreate} />}
      />
    )
  }
  return <FilteredKeys keys={data.data} />
}
