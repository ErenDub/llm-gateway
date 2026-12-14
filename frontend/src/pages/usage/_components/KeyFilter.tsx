import { useApiKeys } from '@/api/queries'

import { FilterSelect } from './FilterSelect'

interface KeyFilterProps {
  value: string | undefined
  onChange: (value: string | undefined) => void
}

export function KeyFilter({ value, onChange }: KeyFilterProps) {
  const { data, error, isPending, refetch } = useApiKeys()
  const options = (data?.data ?? []).map((key) => {
    const revoked = key.status === 'revoked' ? ' (revoked)' : ''
    return { value: key.id, label: `${key.name} · ${key.prefix}${revoked}` }
  })

  return (
    <FilterSelect
      label="Key"
      allLabel="All keys"
      options={options}
      value={value}
      missingLabel={isPending ? 'Loading…' : 'Unknown key'}
      loading={isPending}
      // A failed background refetch keeps the list that is already loaded.
      loadError={
        error && !data
          ? { message: "Couldn't load keys", onRetry: () => void refetch() }
          : undefined
      }
      onChange={onChange}
    />
  )
}
