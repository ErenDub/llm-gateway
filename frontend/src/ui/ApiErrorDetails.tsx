import type { ApiError } from '@/api/client'

import { RequestId } from './RequestId'

// Status 0 means no response, so there is no status, code or request ID to show.
// The client's message already names the gateway's base URL.
export function ApiErrorDetails({ error }: { error: ApiError }) {
  return (
    <>
      <p>{error.message}</p>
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
