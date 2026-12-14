import type { Schema } from '@/api/client'
import {
  Table,
  TableBody,
  TableHead,
  TableHeader,
  TableRow,
} from '@/ui/primitives/table'

import { RequestRow } from './RequestRow'

const HEADINGS = [
  'Time',
  'Key',
  'Model',
  'Served by',
  'Status',
  'Tokens (in / out)',
  'Cost',
  'Latency',
  'Attempts',
]

interface RequestsTableProps {
  requests: Schema<'RequestItem'>[]
  onSelect: (id: string) => void
}

export function RequestsTable({ requests, onSelect }: RequestsTableProps) {
  return (
    <Table aria-label="Recent requests">
      <TableHeader>
        <TableRow>
          {HEADINGS.map((heading) => (
            <TableHead key={heading}>{heading}</TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {requests.map((request) => (
          <RequestRow key={request.id} request={request} onSelect={onSelect} />
        ))}
      </TableBody>
    </Table>
  )
}
