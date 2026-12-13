import { Card, CardContent, CardHeader, CardTitle } from '@/ui/primitives/card'

import type { StreamingChatState } from '../_hooks/useStreamingChat'
import { CopyButton } from './CopyButton'
import { FinishReason } from './FinishReason'
import { NoText } from './NoText'
import { StreamingOutput } from './StreamingOutput'
import { StreamNote } from './StreamNote'

export function StreamingCard({ stream }: { stream: StreamingChatState }) {
  const { status, text, finishReason, error } = stream
  const active = status === 'connecting' || status === 'streaming'

  return (
    <Card>
      <CardHeader className="flex items-center justify-between">
        <CardTitle>
          <h2>Response</h2>
        </CardTitle>
        <FinishReason reason={finishReason} />
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {(active || text) && <StreamingOutput text={text} active={active} />}
        {status === 'done' && !text && <NoText />}
        <StreamNote
          status={status}
          error={error}
          requestId={stream.headers?.requestId ?? null}
        />
        {!active && text && <CopyButton key={text} text={text} />}
      </CardContent>
    </Card>
  )
}
