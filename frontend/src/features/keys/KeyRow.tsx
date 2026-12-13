import type { ApiKeyOut } from '@/api/client'
import { TableCell, TableRow } from '@/components/ui/table'

import { KeyStatusBadge } from './KeyStatusBadge'
import { RelativeTime } from './RelativeTime'
import { RevokeKeyButton } from './RevokeKeyButton'

export function KeyRow({ apiKey }: { apiKey: ApiKeyOut }) {
  const active = apiKey.status === 'active'
  return (
    <TableRow className={active ? undefined : 'text-muted-foreground'}>
      <TableCell className="max-w-64 truncate font-medium" title={apiKey.name}>
        {apiKey.name}
      </TableCell>
      <TableCell className="font-mono">{apiKey.prefix}…</TableCell>
      <TableCell>
        <KeyStatusBadge status={apiKey.status} />
      </TableCell>
      <TableCell>
        <RelativeTime iso={apiKey.created_at} />
      </TableCell>
      <TableCell>
        {apiKey.last_used_at ? (
          <RelativeTime iso={apiKey.last_used_at} />
        ) : (
          'Never'
        )}
      </TableCell>
      <TableCell className="text-right">
        {active && <RevokeKeyButton apiKey={apiKey} />}
      </TableCell>
    </TableRow>
  )
}
