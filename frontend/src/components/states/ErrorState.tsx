import { TriangleAlertIcon } from 'lucide-react'

import { ApiError } from '@/api/client'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'

import { RequestId } from './RequestId'

interface ErrorStateProps {
  error: unknown
  onRetry: () => void
  title?: string
  retryLabel?: string
}

// Status 0 means no response, so there is no status, code or request ID to show.
// The client's message already names the gateway's base URL.
function ApiErrorDetails({ error }: { error: ApiError }) {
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

export function ErrorState({
  error,
  onRetry,
  title = 'Could not load data',
  retryLabel = 'Try again',
}: ErrorStateProps) {
  return (
    <div className="flex flex-col items-start gap-3">
      <Alert variant="destructive">
        <TriangleAlertIcon aria-hidden />
        <AlertTitle>{title}</AlertTitle>
        <AlertDescription className="flex flex-col gap-1">
          {error instanceof ApiError ? (
            <ApiErrorDetails error={error} />
          ) : (
            // Other messages are internal and may quote sensitive values.
            <p>An unexpected error occurred.</p>
          )}
        </AlertDescription>
      </Alert>
      <Button variant="outline" onClick={onRetry}>
        {retryLabel}
      </Button>
    </div>
  )
}
