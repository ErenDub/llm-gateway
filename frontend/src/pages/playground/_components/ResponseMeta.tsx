import {
  type ChatCompletionMeta,
  useRequestDetail,
} from '@/api/queries'
import { RequestId } from '@/ui/RequestId'
import { Card, CardContent } from '@/ui/primitives/card'
import type { CurlRequest } from '@/lib/playground/buildCurl'
import type { UsageRecord } from '@/lib/playground/usageRecord'

import { Attempts } from './Attempts'
import { AttemptsList } from './AttemptsList'
import { CurlButton } from './CurlButton'
import { ServedBy } from './ServedBy'
import { Stats, type StatsProps } from './Stats'

interface ResponseMetaProps {
  /** `clientLatencyMs` is null while the request is in flight. */
  meta: {
    headers: ChatCompletionMeta['headers']
    clientLatencyMs: number | null
  }
  request: CurlRequest
  succeeded: boolean
  clientTtftMs?: StatsProps['clientTtftMs']
  usage?: StatsProps['usage']
}

export function ResponseMeta(props: ResponseMetaProps) {
  const { meta, request, succeeded } = props
  const { deployment, attempts, requestId } = meta.headers
  // The record is written when the request ends, so there is none before then.
  const over = meta.clientLatencyMs !== null
  const detail = useRequestDetail(over ? requestId : null)
  // Without an ID, or if the lookup fails, there is no record to wait for.
  const unavailable = over && (requestId === null || detail.isError)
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
        <Stats
          record={record}
          clientLatencyMs={meta.clientLatencyMs}
          clientTtftMs={props.clientTtftMs}
          usage={props.usage}
        />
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
