import { TriangleAlertIcon } from 'lucide-react'

import { ApiError } from '@/api/client'
import { Alert, AlertDescription, AlertTitle } from '@/ui/primitives/alert'
import { Button } from '@/ui/primitives/button'
import { isUpstreamAccountError } from '@/lib/playground/upstreamError'

import { ErrorDetails } from './ErrorDetails'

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
