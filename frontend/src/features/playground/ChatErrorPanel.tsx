import { TriangleAlertIcon } from 'lucide-react'

import { ApiError } from '@/api/client'
import { RequestId } from '@/components/states/RequestId'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'

const UPSTREAM_ACCOUNT_CODES = new Set([
  'upstream_auth_error',
  'upstream_insufficient_credits',
])

function isUpstreamAccountError({ status, code }: ApiError): boolean {
  return status === 502 && UPSTREAM_ACCOUNT_CODES.has(code ?? '')
}

function errorTitle(error: ApiError): string {
  if (isUpstreamAccountError(error)) {
    return "The gateway couldn't use its upstream account"
  }
  if (error.status === 404 && error.code === 'model_not_found') {
    return 'Unknown model'
  }
  const titles: Partial<Record<number, string>> = {
    0: 'Cannot reach the gateway',
    400: 'The request was rejected',
    401: 'This API key is invalid or revoked',
    429: 'Rate limited upstream',
    504: 'The upstream timed out',
  }
  return titles[error.status] ?? 'Request failed'
}

function ErrorDetails({ error }: { error: ApiError }) {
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

interface ChatErrorPanelProps {
  error: Error
  onRetry: () => void
  onChangeKey: () => void
}

export function ChatErrorPanel(props: ChatErrorPanelProps) {
  const { error, onRetry, onChangeKey } = props
  // Other errors are internal and may quote sensitive values.
  const apiError = error instanceof ApiError ? error : null

  return (
    <div className="flex flex-col items-start gap-3">
      <Alert variant="destructive">
        <TriangleAlertIcon aria-hidden />
        <AlertTitle>
          {apiError ? errorTitle(apiError) : 'Request failed'}
        </AlertTitle>
        <AlertDescription className="flex flex-col gap-1">
          {apiError ? (
            <ErrorDetails error={apiError} />
          ) : (
            <p>An unexpected error occurred.</p>
          )}
        </AlertDescription>
      </Alert>
      <div className="flex gap-2">
        {apiError?.status === 401 && (
          <Button onClick={onChangeKey}>Change key</Button>
        )}
        <Button variant="outline" onClick={onRetry}>
          Try again
        </Button>
      </div>
    </div>
  )
}
