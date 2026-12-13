import type { RequestDetail } from '@/api/client'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatMs } from '@/lib/format'

type Attempt = RequestDetail['attempts'][number]

/** A successful attempt is stored with neither a status code nor an error. */
function outcome({ status_code, error }: Attempt) {
  const failed = status_code !== null || error !== null
  if (!failed) return { failed, text: 'OK' }
  return { failed, text: error ?? `HTTP ${status_code}` }
}

function AttemptRow({ attempt }: { attempt: Attempt }) {
  const { failed, text } = outcome(attempt)
  return (
    <TableRow
      className={
        failed ? 'text-destructive' : 'text-emerald-700 dark:text-emerald-400'
      }
    >
      <TableCell>{attempt.attempt_no}</TableCell>
      <TableCell>{attempt.deployment}</TableCell>
      <TableCell>{attempt.model_id}</TableCell>
      <TableCell className="whitespace-normal">{text}</TableCell>
      <TableCell>{formatMs(attempt.latency_ms)}</TableCell>
    </TableRow>
  )
}

interface AttemptsListProps {
  attempts: Attempt[]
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
