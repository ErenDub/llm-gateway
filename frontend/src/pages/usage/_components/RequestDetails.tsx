import type { RequestDetail } from '@/api/client'
import { AttemptsList } from '@/ui/AttemptsList'
import { RequestId } from '@/ui/RequestId'

import { RequestFacts } from './RequestFacts'

export function RequestDetails({ request }: { request: RequestDetail }) {
  const { error_type, error_message, attempts } = request

  return (
    <div className="flex flex-col gap-6">
      <RequestFacts request={request} />
      {(error_type || error_message) && (
        <section className="flex flex-col gap-1 text-destructive">
          <h3 className="font-medium">Error</h3>
          {error_type && <code>{error_type}</code>}
          {error_message && (
            <p className="break-words whitespace-pre-wrap">{error_message}</p>
          )}
        </section>
      )}
      <RequestId id={request.id} />
      <section className="flex flex-col gap-2">
        <h3 className="font-medium">Attempts</h3>
        {attempts.length > 0 ? (
          <AttemptsList attempts={attempts} />
        ) : (
          <p className="text-muted-foreground">No upstream attempts.</p>
        )}
      </section>
    </div>
  )
}
