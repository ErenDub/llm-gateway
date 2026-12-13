import type { ApiError } from '@/api/client'
import { RequestId } from '@/ui/RequestId'
import { isUpstreamAccountError } from '@/lib/playground/upstreamError'

export function ErrorDetails({ error }: { error: ApiError }) {
  return (
    <>
      <p>{error.message}</p>
      {isUpstreamAccountError(error) && (
        <p>
          Your API key is fine. The problem is between the gateway and its
          provider, so ask whoever runs the gateway to check it.
        </p>
      )}
      {error.status === 400 && error.param && (
        <p>
          Parameter: <code>{error.param}</code>
        </p>
      )}
      {/* Status 0 means no response, so there is no status or code. */}
      {error.status !== 0 && (
        <p className="text-xs">
          HTTP {error.status}
          {error.code && ` · ${error.code}`}
        </p>
      )}
      {error.requestId && <RequestId id={error.requestId} />}
    </>
  )
}
