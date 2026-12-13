import type { Schema } from '@/api/client'
import type { useCatalog } from '@/api/queries'
import { ErrorState } from '@/ui/ErrorState'
import { LoadingState } from '@/ui/LoadingState'

import { AliasSelect } from './AliasSelect'

interface ModelFieldProps {
  catalog: ReturnType<typeof useCatalog>
  selected: Schema<'AliasOut'> | undefined
  onSelect: (name: string) => void
}

export function ModelField({ catalog, selected, onSelect }: ModelFieldProps) {
  const { data, error, isPending, refetch } = catalog

  if (isPending) {
    return <LoadingState variant="inline" label="Loading models…" />
  }
  // A failed background refetch keeps the list that is already loaded.
  if (!data) {
    return <ErrorState error={error} onRetry={() => void refetch()} />
  }
  if (!selected) {
    return <p className="text-sm text-muted-foreground">No model aliases</p>
  }
  return (
    <AliasSelect aliases={data.data} selected={selected} onSelect={onSelect} />
  )
}
