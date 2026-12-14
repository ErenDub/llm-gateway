import { TriangleAlertIcon } from 'lucide-react'

import { useRequestDetail } from '@/api/queries'
import { Alert, AlertDescription, AlertTitle } from '@/ui/primitives/alert'

import type { StreamingChatState } from '../_hooks/useStreamingChat'

type StreamNoteProps = Pick<StreamingChatState, 'status' | 'error'> & {
  requestId: string | null
}

/** How the stream ended, if not normally, and what the gateway recorded. */
export function StreamNote({ status, error, requestId }: StreamNoteProps) {
  const unfinished = status === 'stopped' || status === 'interrupted'
  const { data: record } = useRequestDetail(unfinished ? requestId : null)

  if (status === 'stopped') {
    return (
      <div role="status" className="text-sm text-muted-foreground">
        <p>Stopped by you</p>
        {record && (
          <p>
            {record.cancelled
              ? 'Recorded as cancelled'
              : 'Not recorded as cancelled'}
          </p>
        )}
      </div>
    )
  }
  if (status !== 'interrupted') return null
  return (
    <Alert className="border-amber-500 bg-amber-500/10 text-amber-700 dark:text-amber-400">
      <TriangleAlertIcon aria-hidden />
      <AlertTitle>The stream ended unexpectedly</AlertTitle>
      {(error || record?.error_type) && (
        <AlertDescription>
          {error && (
            <p>
              {error.message}
              {error.code && ` (${error.code})`}
            </p>
          )}
          {record?.error_type && (
            <p>
              Recorded as <code>{record.error_type}</code>
            </p>
          )}
        </AlertDescription>
      )}
    </Alert>
  )
}
