import { MessageSquareIcon } from 'lucide-react'
import { useEffect, useState } from 'react'

import type { ChatCompletion } from '@/api/client'
import { ChatError, type useChatCompletion } from '@/api/queries'
import { EmptyState } from '@/components/states/EmptyState'
import { LoadingState } from '@/components/states/LoadingState'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'

import { ChatErrorPanel } from './ChatErrorPanel'
import { ResponseMeta } from './ResponseMeta'

function PendingResponse({ startedAt }: { startedAt: number }) {
  const [seconds, setSeconds] = useState(0)

  useEffect(() => {
    // Read from the clock: timers are throttled in background tabs.
    const tick = () => setSeconds(Math.floor((Date.now() - startedAt) / 1000))
    const timer = setInterval(tick, 250)
    return () => clearInterval(timer)
  }, [startedAt])

  // The count stays outside the status region, so it is not read out each second.
  return (
    <div className="flex flex-col items-center">
      <LoadingState label="Waiting for a response…" />
      <p className="text-sm text-muted-foreground">{seconds} s elapsed</p>
    </div>
  )
}

function FinishReason({ reason }: { reason: string | null | undefined }) {
  if (!reason) return null
  if (reason !== 'length') return <Badge variant="outline">{reason}</Badge>
  return (
    <Badge
      variant="outline"
      className="border-amber-500 bg-amber-500/10 text-amber-700 dark:text-amber-400"
    >
      Stopped at max tokens
    </Badge>
  )
}

const COPY_LABELS = {
  idle: 'Copy response',
  copied: 'Copied ✓',
  failed: 'Copy response',
}

function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<keyof typeof COPY_LABELS>('idle')

  async function copy(): Promise<void> {
    try {
      // Throws too where the clipboard API is missing, e.g. on plain HTTP.
      await navigator.clipboard.writeText(text)
      setState('copied')
    } catch {
      setState('failed')
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-3">
      <Button variant="outline" size="sm" onClick={() => void copy()}>
        {COPY_LABELS[state]}
      </Button>
      {state === 'failed' && (
        <p role="status">Could not copy. Select the text and copy it.</p>
      )}
    </div>
  )
}

function CompletionCard({ body }: { body: ChatCompletion }) {
  const choice = body.choices[0]
  const text = choice?.message.content

  return (
    <Card>
      <CardHeader className="flex items-center justify-between">
        <CardTitle>
          <h2>Response</h2>
        </CardTitle>
        <FinishReason reason={choice?.finish_reason} />
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {text ? (
          <>
            <p className="break-words whitespace-pre-wrap">{text}</p>
            <CopyButton key={body.id} text={text} />
          </>
        ) : (
          <p className="text-muted-foreground">
            No text returned. The model may have spent all tokens on reasoning;
            try a higher max tokens.
          </p>
        )}
      </CardContent>
    </Card>
  )
}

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
