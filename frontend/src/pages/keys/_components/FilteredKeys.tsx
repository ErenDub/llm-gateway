import { useState } from 'react'

import type { ApiKeyOut } from '@/api/client'

import { filterKeys, type KeyFilter } from '@/lib/keys/filter'
import { KeysTable } from './KeysTable'
import { KeyStatusFilter } from './KeyStatusFilter'

export function FilteredKeys({ keys }: { keys: ApiKeyOut[] }) {
  const [filter, setFilter] = useState<KeyFilter>('all')
  const visible = filterKeys(keys, filter)

  return (
    <div className="flex flex-col gap-4">
      <KeyStatusFilter value={filter} onChange={setFilter} />
      {visible.length === 0 ? (
        <p role="status" className="py-8 text-center text-muted-foreground">
          No {filter} keys
        </p>
      ) : (
        <KeysTable keys={visible} />
      )}
    </div>
  )
}
