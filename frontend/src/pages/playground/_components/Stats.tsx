import type { RequestDetail } from '@/api/client'
import type { ChatCompletionChunk } from '@/api/stream'
import { Skeleton } from '@/ui/primitives/skeleton'
import { formatCost, formatMs } from '@/lib/format'
import type { UsageRecord } from '@/lib/playground/usageRecord'
import { Stat } from '@/ui/Stat'
import { TokenCount } from '@/ui/TokenCount'

export interface StatsProps {
  record: UsageRecord
  /** Null while the request is in flight. */
  clientLatencyMs: number | null
  /** Passed for streamed replies only; null until the first token. */
  clientTtftMs?: number | null
  /** The stream's own token counts, shown until the record loads. */
  usage?: ChatCompletionChunk['usage']
}

const PENDING = <Skeleton className="h-5 w-16" />

export function Stats(props: StatsProps) {
  const { record, clientLatencyMs, clientTtftMs, usage } = props
  const streamed = clientTtftMs !== undefined
  const show = (format: (found: RequestDetail) => string) =>
    record ? format(record) : PENDING
  const input = record?.input_tokens ?? usage?.prompt_tokens
  const output = record?.output_tokens ?? usage?.completion_tokens
  // The stream's own counts come from the upstream, so only a record's can be estimates.
  const estimated = record?.usage_estimated ?? false
  const tokens = (count: number | undefined) =>
    count === undefined ? (
      PENDING
    ) : (
      <TokenCount count={count} estimated={estimated} />
    )

  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      {(record !== null || usage) && (
        <>
          <Stat term="Input tokens">{tokens(input)}</Stat>
          <Stat term="Output tokens">{tokens(output)}</Stat>
        </>
      )}
      {record !== null && (
        <>
          {/* Only ever the gateway's own figure. */}
          <Stat term="Cost">{show((r) => formatCost(r.cost))}</Stat>
          <Stat term="Server latency">
            {show((r) => formatMs(r.latency_ms))}
          </Stat>
        </>
      )}
      <Stat term="Client latency">
        {clientLatencyMs === null ? PENDING : formatMs(clientLatencyMs)}
      </Stat>
      {record && record.ttft_ms !== null && (
        <Stat
          term={streamed ? 'Server time to first token' : 'Time to first token'}
        >
          {formatMs(record.ttft_ms)}
        </Stat>
      )}
      {streamed && (
        <Stat term="Client time to first token">{formatMs(clientTtftMs)}</Stat>
      )}
    </dl>
  )
}
