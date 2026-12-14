import { useCatalog } from '@/api/queries'

import { FilterSelect } from './FilterSelect'

interface ModelFilterProps {
  value: string | undefined
  onChange: (value: string | undefined) => void
}

export function ModelFilter({ value, onChange }: ModelFilterProps) {
  const { data, isPending } = useCatalog()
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
      onChange={onChange}
    />
  )
}
