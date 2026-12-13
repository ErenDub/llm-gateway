import {
  type ChatCompletionInput,
  type ChatCompletionMeta,
  useRequestDetail,
} from '@/api/queries'
import { RequestId } from '@/ui/RequestId'
import { Card, CardContent } from '@/ui/primitives/card'
import type { UsageRecord } from '@/lib/playground/usageRecord'

import { Attempts } from './Attempts'
import { AttemptsList } from './AttemptsList'
import { CurlButton } from './CurlButton'
import { ServedBy } from './ServedBy'
import { Stats } from './Stats'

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
