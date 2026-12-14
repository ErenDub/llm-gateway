import type { RequestDetail } from '@/api/client'
import { Badge } from '@/ui/primitives/badge'
import { TableCell, TableRow } from '@/ui/primitives/table'
import { formatMs } from '@/lib/format'

type Attempt = RequestDetail['attempts'][number]

/** The gateway stores an injected fault as "<kind>: injected: <message>". */
const INJECTED = /^((?:http|timeout): )?injected: /

/** A successful attempt is stored with neither a status code nor an error. */
function outcome({ status_code, error }: Attempt) {
  const failed = status_code !== null || error !== null
  if (!failed) return { failed, injected: false, text: 'OK' }
  const text = error ?? `HTTP ${status_code}`
  return {
    failed,
    injected: INJECTED.test(text),
    text: text.replace(INJECTED, '$1'),
  }
}

export function AttemptRow({ attempt }: { attempt: Attempt }) {
  const { failed, injected, text } = outcome(attempt)
  return (
    <TableRow
      className={
        failed ? 'text-destructive' : 'text-emerald-700 dark:text-emerald-400'
      }
    >
      <TableCell>{attempt.attempt_no}</TableCell>
      <TableCell>{attempt.deployment}</TableCell>
      <TableCell>{attempt.model_id}</TableCell>
      <TableCell className="whitespace-normal">
        {injected && (
          <Badge variant="outline" className="mr-2">
            Injected
          </Badge>
        )}
        {text}
      </TableCell>
      <TableCell>{formatMs(attempt.latency_ms)}</TableCell>
    </TableRow>
  )
}
