import type { KeyboardEvent } from 'react'

import type { Schema } from '@/api/client'
import { formatCost, formatMs, formatTokens } from '@/lib/format'
import { TableCell, TableRow } from '@/ui/primitives/table'
import { EstimatedBadge } from '@/ui/EstimatedBadge'
import { RequestStatusBadge } from '@/ui/RequestStatusBadge'

import { AttemptsCount } from './AttemptsCount'
import { RequestTime } from './RequestTime'
import { StreamIcon } from './StreamIcon'

interface RequestRowProps {
  request: Schema<'RequestItem'>
  onSelect: (id: string) => void
}

export function RequestRow({ request, onSelect }: RequestRowProps) {
  function selectByKey(event: KeyboardEvent) {
    // Keys pressed on a focused child, such as a tooltip, are not for the row.
    if (event.target !== event.currentTarget) return
    if (event.key !== 'Enter' && event.key !== ' ') return
    event.preventDefault()
    onSelect(request.id)
  }

  return (
    <TableRow
      tabIndex={0}
      className="cursor-pointer outline-ring focus-visible:bg-muted focus-visible:outline-2 focus-visible:-outline-offset-2"
      onClick={() => onSelect(request.id)}
      onKeyDown={selectByKey}
    >
      <TableCell>
        <RequestTime iso={request.created_at} />
      </TableCell>
      <TableCell>{request.api_key.name}</TableCell>
      <TableCell>{request.alias}</TableCell>
      <TableCell>{request.final_deployment ?? '—'}</TableCell>
      <TableCell>
        <span className="flex items-center gap-2">
          <RequestStatusBadge
            statusCode={request.status_code}
            errorType={request.error_type}
            cancelled={request.cancelled}
          />
          {request.stream && <StreamIcon />}
        </span>
      </TableCell>
      <TableCell>
        {formatTokens(request.input_tokens, request.usage_estimated)} /{' '}
        {formatTokens(request.output_tokens, request.usage_estimated)}
        {/* One badge for the pair: they are estimated together. */}
        {request.usage_estimated && (
          <>
            {' '}
            <EstimatedBadge />
          </>
        )}
      </TableCell>
      <TableCell>{formatCost(request.cost)}</TableCell>
      <TableCell>{formatMs(request.latency_ms)}</TableCell>
      <TableCell>
        <AttemptsCount count={request.attempts_count} />
      </TableCell>
    </TableRow>
  )
}
