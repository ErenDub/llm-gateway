import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type Dispatch,
  type SetStateAction,
} from 'react'

import { ApiError } from '@/api/client'
import { gatewayHeaders, type ChatCompletionMeta } from '@/api/queries'
import {
  streamChatCompletion,
  type ChatCompletionChunk,
  type ChatRequest,
} from '@/api/stream'
import { StreamError } from '@/lib/sse'

export type StreamingStatus =
  | 'idle'
  | 'connecting'
  | 'streaming'
  | 'done'
  | 'stopped'
  | 'interrupted'
  | 'error'

export interface StreamingChatState {
  status: StreamingStatus
  text: string
  finishReason: string | null
  usage: NonNullable<ChatCompletionChunk['usage']> | null
  /** Null until the response starts. */
  headers: ChatCompletionMeta['headers'] | null
  /** Measured in the browser, up to the first content delta. */
  clientTtftMs: number | null
  clientLatencyMs: number | null
  error: ApiError | StreamError | null
}

const IDLE: StreamingChatState = {
  status: 'idle',
  text: '',
  finishReason: null,
  usage: null,
  headers: null,
  clientTtftMs: null,
  clientLatencyMs: null,
  error: null,
}

/** One request. It is current only while the hook's ref still points to it. */
interface Run {
  controller: AbortController
  startedAt: number
  /** Text received but not yet put into state. */
  pending: string
  frame: number | null
}

type SetState = Dispatch<SetStateAction<StreamingChatState>>
type Ending = Pick<StreamingChatState, 'status'> &
  Partial<Pick<StreamingChatState, 'error' | 'headers'>>

function newRun(): Run {
  return {
    controller: new AbortController(),
    startedAt: performance.now(),
    pending: '',
    frame: null,
  }
}

function patch(setState: SetState, changes: Partial<StreamingChatState>) {
  setState((state) => ({ ...state, ...changes }))
}

function cancelFrame(run: Run) {
  if (run.frame !== null) cancelAnimationFrame(run.frame)
  run.frame = null
}

function flush(run: Run, setState: SetState) {
  cancelFrame(run)
  const text = run.pending
  run.pending = ''
  if (text) setState((state) => ({ ...state, text: state.text + text }))
}

/** At most one text update per animation frame. */
function append(run: Run, text: string, setState: SetState) {
  run.pending += text
  run.frame ??= requestAnimationFrame(() => flush(run, setState))
}

function settle(run: Run, ending: Ending, setState: SetState) {
  flush(run, setState)
  const clientLatencyMs = performance.now() - run.startedAt
  patch(setState, { ...ending, clientLatencyMs })
}

/** Returns the finish reason, or null if the stream ended without one. */
async function readReply(
  run: Run,
  chunks: AsyncGenerator<ChatCompletionChunk>,
  setState: SetState,
): Promise<string | null> {
  let finishReason: string | null = null
  let started = false
  for await (const { choices, usage } of chunks) {
    const content = choices[0]?.delta.content
    if (content) {
      if (!started) {
        const clientTtftMs = performance.now() - run.startedAt
        patch(setState, { status: 'streaming', clientTtftMs })
        started = true
      }
      append(run, content, setState)
    }
    const reason = choices[0]?.finish_reason
    if (reason) {
      finishReason = reason
      patch(setState, { finishReason })
    }
    if (usage) patch(setState, { usage })
  }
  return finishReason
}

/** The request failed before there was a stream to read. */
function requestFailure(error: unknown): Ending {
  const apiError =
    error instanceof ApiError
      ? error
      : new ApiError(String(error), { status: 0 })
  return {
    status: 'error',
    error: apiError,
    headers: apiError.headers ? gatewayHeaders(apiError.headers) : null,
  }
}

/** The stream broke off; what has arrived so far is kept. */
function streamFailure(error: unknown): Ending {
  const known = error instanceof ApiError || error instanceof StreamError
  return {
    status: 'interrupted',
    error: known ? error : new StreamError(String(error), null),
  }
}

/** Resolves with how the run ended. An aborted run's ending is to be ignored. */
async function execute(
  run: Run,
  request: ChatRequest,
  apiKey: string,
  setState: SetState,
): Promise<Ending> {
  const { signal } = run.controller
  let stream
  try {
    stream = await streamChatCompletion({ apiKey, body: request, signal })
  } catch (error) {
    return requestFailure(error)
  }
  if (!signal.aborted) patch(setState, { headers: stream.headers })
  try {
    const finishReason = await readReply(run, stream.chunks, setState)
    return { status: finishReason === null ? 'interrupted' : 'done' }
  } catch (error) {
    return streamFailure(error)
  }
}

export function useStreamingChat() {
  const [state, setState] = useState(IDLE)
  const runRef = useRef<Run | null>(null)

  // Every abort goes through here. The run stops being current first, so the
  // AbortError it then raises is ignored.
  const abandon = useCallback(() => {
    const run = runRef.current
    if (!run) return
    runRef.current = null
    cancelFrame(run)
    run.controller.abort()
  }, [])

  useEffect(() => abandon, [abandon])

  const start = useCallback(
    (request: ChatRequest, apiKey: string) => {
      abandon()
      const run = newRun()
      runRef.current = run
      setState({ ...IDLE, status: 'connecting' })
      void execute(run, request, apiKey, setState).then((ending) => {
        if (runRef.current !== run) return
        runRef.current = null
        settle(run, ending, setState)
      })
    },
    [abandon],
  )

  const stop = useCallback(() => {
    const run = runRef.current
    if (!run) return
    settle(run, { status: 'stopped' }, setState)
    abandon()
  }, [abandon])

  const reset = useCallback(() => {
    abandon()
    setState(IDLE)
  }, [abandon])

  return { ...state, start, stop, reset }
}
