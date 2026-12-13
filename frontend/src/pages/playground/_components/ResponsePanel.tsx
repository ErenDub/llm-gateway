import { MessageSquareIcon } from 'lucide-react'

import { ChatError, type useChatCompletion } from '@/api/queries'
import { EmptyState } from '@/ui/EmptyState'

import { ChatErrorPanel } from './ChatErrorPanel'
import { CompletionCard } from './CompletionCard'
import { PendingResponse } from './PendingResponse'
import { ResponseMeta } from './ResponseMeta'

interface ResponsePanelProps {
  chat: ReturnType<typeof useChatCompletion>
  onChangeKey: () => void
}

export function ResponsePanel({ chat, onChangeKey }: ResponsePanelProps) {
  if (chat.isPending) return <PendingResponse startedAt={chat.submittedAt} />
  if (chat.isError) {
    return (
      <div className="flex flex-col gap-6">
        <ChatErrorPanel
          error={chat.error}
          onRetry={() => chat.mutate(chat.variables)}
          onChangeKey={onChangeKey}
        />
        {chat.error instanceof ChatError && (
          <ResponseMeta
            key={chat.submittedAt}
            meta={chat.error.meta}
            request={chat.variables}
            succeeded={false}
          />
        )}
      </div>
    )
  }
  if (chat.isSuccess) {
    return (
      <div className="flex flex-col gap-6">
        <CompletionCard body={chat.data.body} />
        <ResponseMeta
          key={chat.submittedAt}
          meta={chat.data}
          request={chat.variables}
          succeeded
        />
      </div>
    )
  }
  return (
    <EmptyState
      icon={MessageSquareIcon}
      title="No response yet"
      description="Send a message to see the response here"
    />
  )
}
