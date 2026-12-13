import { apiBaseUrl } from '@/config'
import { readSSE } from '@/lib/sse'

import {
  ApiError,
  buildRequest,
  toApiError,
  toNetworkError,
  type ChatCompletionRequest,
} from './client'
import { gatewayHeaders, type ChatCompletionMeta } from './queries'

/** The stream fields are set by `streamChatCompletion`. */
export type ChatRequest = Omit<
  ChatCompletionRequest,
  'stream' | 'stream_options'
>

/** The parts of an OpenAI stream chunk the console reads. */
export interface ChatCompletionChunk {
  id: string
  model: string
  /** Empty in the final chunk that carries `usage`. */
  choices: {
    index: number
    delta: { role?: string; content?: string | null }
    finish_reason: string | null
  }[]
  usage?: {
    prompt_tokens: number
    completion_tokens: number
    total_tokens: number
  } | null
}

export interface ChatStream {
  headers: ChatCompletionMeta['headers']
  /** Iterate to release the connection; to drop it unread, abort the signal. */
  chunks: AsyncGenerator<ChatCompletionChunk>
}

interface StreamOptions {
  apiKey: string
  body: ChatRequest
  signal: AbortSignal
}

function streamRequest({ apiKey, body, signal }: StreamOptions): RequestInit {
  const init = buildRequest(
    {
      auth: 'key',
      method: 'POST',
      body: {
        ...body,
        stream: true,
        stream_options: { include_usage: true },
      },
      signal,
    },
    apiKey,
  )
  const headers = new Headers(init.headers)
  headers.set('Accept', 'text/event-stream')
  return { ...init, headers }
}

/** Resolves once the response has started; throws for an error response. */
async function openStream(init: RequestInit): Promise<Response> {
  try {
    const response = await fetch(`${apiBaseUrl}/v1/chat/completions`, init)
    if (response.ok) return response
    throw toApiError(response, await response.text(), false)
  } catch (error) {
    throw toNetworkError(error)
  }
}

/** `readSSE`, with a dropped connection reported the same way as by `fetch`. */
async function* readChunks(
  body: ReadableStream<Uint8Array>,
  signal: AbortSignal,
): AsyncGenerator<ChatCompletionChunk> {
  try {
    yield* readSSE(body, signal) as AsyncGenerator<ChatCompletionChunk>
  } catch (error) {
    throw toNetworkError(error)
  }
}

export async function streamChatCompletion(
  options: StreamOptions,
): Promise<ChatStream> {
  const response = await openStream(streamRequest(options))
  if (!response.body) {
    throw new ApiError('The gateway returned an empty response.', {
      status: response.status,
      headers: response.headers,
    })
  }
  return {
    headers: gatewayHeaders(response.headers),
    chunks: readChunks(response.body, options.signal),
  }
}
