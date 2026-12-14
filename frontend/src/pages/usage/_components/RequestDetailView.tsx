import { SearchXIcon } from 'lucide-react'

import { useRequestDetail } from '@/api/queries'
import { formatDateTime } from '@/lib/format'
import { EmptyState } from '@/ui/EmptyState'
import { ErrorState } from '@/ui/ErrorState'
import { LoadingState } from '@/ui/LoadingState'
import {
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/ui/primitives/sheet'
import { RequestStatusBadge } from '@/ui/RequestStatusBadge'

import { RequestDetails } from './RequestDetails'

export function RequestDetailView({ requestId }: { requestId: string }) {
  const { data, error, refetch } = useRequestDetail(requestId)

  return (
    <>
      <SheetHeader className="pr-12">
        <div className="flex flex-wrap items-center gap-2">
          <SheetTitle>{data?.alias ?? 'Request details'}</SheetTitle>
          {data && (
            <RequestStatusBadge
              statusCode={data.status_code}
              errorType={data.error_type}
              cancelled={data.cancelled}
            />
          )}
        </div>
        <SheetDescription>
          {data ? formatDateTime(data.created_at) : 'One gateway request.'}
        </SheetDescription>
      </SheetHeader>
      <div className="px-4 pb-4">
        {data && <RequestDetails request={data} />}
        {/* Null, not an error, is how the query reports a 404. */}
        {data === null && (
          <EmptyState
            icon={SearchXIcon}
            title="This request was not found"
            description="It may have been removed, or the link is wrong."
          />
        )}
        {data === undefined &&
          (error ? (
            <ErrorState error={error} onRetry={() => void refetch()} />
          ) : (
            <LoadingState variant="table" />
          ))}
      </div>
    </>
  )
}
