import { useState } from 'react'

import { useChatCompletion, type ChatCompletionInput } from '@/api/queries'
import type { CurlRequest } from '@/lib/playground/buildCurl'

import { useStreamingChat } from './useStreamingChat'

/** Sends either way. Only the latest request's response is kept. */
export function usePlaygroundChat(apiKey: string | null) {
  const chat = useChatCompletion(apiKey)
  const stream = useStreamingChat()
  const [streamed, setStreamed] = useState<CurlRequest | null>(null)
  const streaming =
    stream.status === 'connecting' || stream.status === 'streaming'

  function startStream(request: CurlRequest): void {
    // Sending is blocked without a key; the check narrows the type.
    if (apiKey === null) return
    chat.reset()
    setStreamed(request)
    stream.start(request, apiKey)
  }

  function send(request: ChatCompletionInput, useStream: boolean): void {
    if (useStream) {
      startStream({ ...request, stream: true })
      return
    }
    stream.reset()
    chat.mutate(request)
  }

  return {
    chat,
    stream,
    /** The last streamed request, or null while there is no streamed reply. */
    streamed: stream.status === 'idle' ? null : streamed,
    streaming,
    pending: chat.isPending || streaming,
    send,
    retryStream: () => streamed && startStream(streamed),
  }
}
