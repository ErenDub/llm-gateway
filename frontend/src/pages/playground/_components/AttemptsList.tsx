import type { RequestDetail } from '@/api/client'
import {
  Table,
  TableBody,
  TableHead,
  TableHeader,
  TableRow,
} from '@/ui/primitives/table'

import { AttemptRow } from './AttemptRow'

interface AttemptsListProps {
  attempts: RequestDetail['attempts']
  /** Whether it starts expanded. */
  open: boolean
}

export function AttemptsList({ attempts, open }: AttemptsListProps) {
  if (attempts.length === 0) return null
  return (
    <details open={open}>
      <summary className="cursor-pointer text-sm font-medium">Attempts</summary>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>#</TableHead>
            <TableHead>Deployment</TableHead>
            <TableHead>Model ID</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Latency</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {attempts.map((attempt) => (
            <AttemptRow key={attempt.attempt_no} attempt={attempt} />
          ))}
        </TableBody>
      </Table>
    </details>
  )
}
