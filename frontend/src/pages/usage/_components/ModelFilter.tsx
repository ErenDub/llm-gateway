import { useCatalog } from '@/api/queries'

import { FilterSelect } from './FilterSelect'

interface ModelFilterProps {
  value: string | undefined
  onChange: (value: string | undefined) => void
}

export function ModelFilter({ value, onChange }: ModelFilterProps) {
  const { data, error, isPending, refetch } = useCatalog()
  const options = (data?.data ?? []).map(({ name }) => ({
    value: name,
    label: name,
  }))

  return (
    <FilterSelect
      label="Model"
      allLabel="All models"
      options={options}
      value={value}
      // A logged alias may have left the catalog; its name still says what it is.
      missingLabel={value ?? ''}
      loading={isPending}
      // A failed background refetch keeps the list that is already loaded.
      loadError={
        error && !data
          ? { message: "Couldn't load models", onRetry: () => void refetch() }
          : undefined
      }
      onChange={onChange}
    />
  )
}
