import type { Schema } from '@/api/client'
import { formatMs, formatTokens } from '@/lib/format'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/ui/primitives/table'

import { ErrorRateBar } from './ErrorRateBar'

interface ProviderStatsTableProps {
  /** What `key` names, as the first column's heading. */
  heading: 'Provider' | 'Deployment'
  /** Shown in the order given. */
  stats: Schema<'ProviderStat'>[]
}

export function ProviderStatsTable({
  heading,
  stats,
}: ProviderStatsTableProps) {
  return (
    <Table aria-label="Error rate per provider">
      <TableHeader>
        <TableRow>
          <TableHead>{heading}</TableHead>
          <TableHead>Attempts</TableHead>
          <TableHead>Failures</TableHead>
          <TableHead>Error rate</TableHead>
          <TableHead>Avg latency</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {stats.map((stat) => (
          <TableRow key={stat.key}>
            <TableCell>{stat.key}</TableCell>
            {/* formatTokens is the grouped-integer format. */}
            <TableCell>{formatTokens(stat.attempts)}</TableCell>
            <TableCell>{formatTokens(stat.failures)}</TableCell>
            <TableCell>
              <ErrorRateBar rate={stat.error_rate} />
            </TableCell>
            <TableCell>{formatMs(stat.avg_latency_ms)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
