import type { RequestDetail } from '@/api/client'
import { Skeleton } from '@/ui/primitives/skeleton'
import { formatCost, formatMs, formatTokens } from '@/lib/format'
import type { UsageRecord } from '@/lib/playground/usageRecord'

import { Stat } from './Stat'

export function Stats(props: { record: UsageRecord; clientLatencyMs: number }) {
  const { record, clientLatencyMs } = props
  const show = (format: (found: RequestDetail) => string) =>
    record ? format(record) : <Skeleton className="h-5 w-16" />

  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      {record !== null && (
        <>
          <Stat term="Input tokens">
            {show((r) => formatTokens(r.input_tokens))}
          </Stat>
          <Stat term="Output tokens">
            {show((r) => formatTokens(r.output_tokens))}
          </Stat>
          <Stat term="Cost">{show((r) => formatCost(r.cost))}</Stat>
          <Stat term="Server latency">
            {show((r) => formatMs(r.latency_ms))}
          </Stat>
        </>
      )}
      <Stat term="Client latency">{formatMs(clientLatencyMs)}</Stat>
      {record && record.ttft_ms !== null && (
        <Stat term="Time to first token">{formatMs(record.ttft_ms)}</Stat>
      )}
    </dl>
  )
}
