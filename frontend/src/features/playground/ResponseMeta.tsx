import type { ReactNode } from 'react'

import type { RequestDetail } from '@/api/client'
import {
  type ChatCompletionInput,
  type ChatCompletionMeta,
  useRequestDetail,
} from '@/api/queries'
import { RequestId } from '@/components/states/RequestId'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { formatCost, formatMs, formatTokens } from '@/lib/format'

import { AttemptsList } from './AttemptsList'
import { CurlButton } from './CurlButton'

/** `record` is undefined while loading and null if there is none. */
type UsageRecord = RequestDetail | null | undefined

interface ServedByProps {
  deployment: string | null
  record: UsageRecord
  succeeded: boolean
}

function ServedBy({ deployment, record, succeeded }: ServedByProps) {
  const served = deployment ?? record?.final_deployment
  if (!served) {
    return succeeded ? null : <p>No deployment served this request</p>
  }
  const attempt = record?.attempts.findLast((a) => a.deployment === served)
  return (
    <div>
      <p>
        Served by <strong>{served}</strong>
      </p>
      {attempt && (
        <p className="text-muted-foreground">
          {attempt.model_id.split('/')[0]} via {attempt.provider}
        </p>
      )}
    </div>
  )
}

function Attempts({ count, succeeded }: { count: number; succeeded: boolean }) {
  const failures = count - 1
  const plural = failures === 1 ? 'failure' : 'failures'
  return (
    <p className="flex flex-wrap items-center gap-2">
      <span>
        {count} {count === 1 ? 'attempt' : 'attempts'}
      </span>
      {count > 1 && (
        <Badge
          variant="outline"
          className="border-amber-500 bg-amber-500/10 text-amber-700 dark:text-amber-400"
        >
          {succeeded ? `fell back after ${failures} ${plural}` : 'none succeeded'}
        </Badge>
      )}
    </p>
  )
}

function Stat({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{term}</dt>
      <dd>{children}</dd>
    </div>
  )
}

function Stats(props: { record: UsageRecord; clientLatencyMs: number }) {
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

interface ResponseMetaProps {
  meta: ChatCompletionMeta
  request: ChatCompletionInput
  succeeded: boolean
}

export function ResponseMeta(props: ResponseMetaProps) {
  const { meta, request, succeeded } = props
  const { deployment, attempts, requestId } = meta.headers
  const detail = useRequestDetail(requestId)
  // Without an ID, or if the lookup fails, there is no record to wait for.
  const unavailable = requestId === null || detail.isError
  const record: UsageRecord = unavailable ? null : detail.data
  const count = attempts ?? record?.attempts_count

  return (
    <Card>
      <CardContent className="flex flex-col gap-4">
        <ServedBy
          deployment={deployment}
          record={record}
          succeeded={succeeded}
        />
        {count !== undefined && count > 0 && (
          <Attempts count={count} succeeded={succeeded} />
        )}
        <Stats record={record} clientLatencyMs={meta.clientLatencyMs} />
        {record === null && (
          <p className="text-muted-foreground">Usage record not available</p>
        )}
        {record && (
          // Open after a failure: the attempts are what explain it.
          <AttemptsList attempts={record.attempts} open={!succeeded} />
        )}
        {/* After a failure the error panel shows it. */}
        {succeeded && requestId && <RequestId id={requestId} />}
        <CurlButton request={request} />
      </CardContent>
    </Card>
  )
}
