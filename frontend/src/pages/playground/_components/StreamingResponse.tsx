import type { StreamingChatState } from '../_hooks/useStreamingChat'
import { ChatErrorPanel } from './ChatErrorPanel'
import { ResponseMeta } from './ResponseMeta'
import { StreamingCard } from './StreamingCard'
import type { CurlRequest } from '@/lib/playground/buildCurl'

const NO_HEADERS = { deployment: null, attempts: null, requestId: null }

interface StreamingResponseProps {
  stream: StreamingChatState
  request: CurlRequest
  onRetry: () => void
  onChangeKey: () => void
}

export function StreamingResponse(props: StreamingResponseProps) {
  const { stream, request, onRetry, onChangeKey } = props
  const { status, error, clientLatencyMs } = stream
  const failed = status === 'error'
  const { headers } = stream

  return (
    <div className="flex flex-col gap-6">
      {failed && error ? (
        <ChatErrorPanel
          error={error}
          onRetry={onRetry}
          onChangeKey={onChangeKey}
        />
      ) : (
        <StreamingCard stream={stream} />
      )}
      {/* From the first of: the response starting, the request ending. */}
      {(headers || clientLatencyMs !== null) && (
        <ResponseMeta
          meta={{ headers: headers ?? NO_HEADERS, clientLatencyMs }}
          request={request}
          succeeded={!failed}
          clientTtftMs={stream.clientTtftMs}
          usage={stream.usage}
        />
      )}
    </div>
  )
}
