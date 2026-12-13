import { TriangleAlertIcon } from 'lucide-react'

import { ApiError } from '@/api/client'
import { Alert, AlertDescription, AlertTitle } from '@/ui/primitives/alert'
import { Button } from '@/ui/primitives/button'

import { ApiErrorDetails } from './ApiErrorDetails'

interface ErrorStateProps {
  error: unknown
  onRetry: () => void
  title?: string
  retryLabel?: string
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
