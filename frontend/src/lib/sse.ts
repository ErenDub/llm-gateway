/** An error the server reported inside the stream. */
export class StreamError extends Error {
  code: string | null

  constructor(message: string, code: string | null) {
    super(message)
    this.name = 'StreamError'
    this.code = code
  }
}

const EVENT_BOUNDARY = /\r?\n\r?\n/
const PREVIEW_LENGTH = 80

/** The joined `data:` lines; comments and all other fields are dropped. */
function eventData(event: string): string {
  return event
    .split(/\r?\n/)
    .filter((line) => line.startsWith('data:'))
    .map((line) => line.slice('data:'.length).replace(/^ /, ''))
    .join('\n')
}

function toStreamError(error: unknown): StreamError {
  const { message, code } = (error ?? {}) as {
    message?: unknown
    code?: unknown
  }
  return new StreamError(
    typeof message === 'string' ? message : 'The stream reported an error.',
    typeof code === 'string' || typeof code === 'number' ? String(code) : null,
  )
}

function parseData(data: string): unknown {
  let parsed: unknown
  try {
    parsed = JSON.parse(data)
  } catch {
    const preview = data.slice(0, PREVIEW_LENGTH)
    throw new Error(`Invalid JSON in stream: ${preview}`)
  }
  if (typeof parsed === 'object' && parsed !== null && 'error' in parsed) {
    throw toStreamError(parsed.error)
  }
  return parsed
}

/** Raw event blocks. An unterminated one at the end of the stream is dropped. */
async function* readEvents(
  reader: ReadableStreamDefaultReader<Uint8Array>,
  signal?: AbortSignal,
): AsyncGenerator<string> {
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    // An abort cancels the reader, which looks like a normal end of stream.
    signal?.throwIfAborted()
    if (done) return
    buffer += decoder.decode(value, { stream: true })
    const events = buffer.split(EVENT_BOUNDARY)
    buffer = events.pop() ?? ''
    for (const event of events) {
      signal?.throwIfAborted()
      yield event
    }
  }
}

/**
 * Yields the parsed JSON of each server-sent event until `[DONE]` or the end of
 * the stream. Takes ownership of `body`: it is cancelled when the generator
 * finishes for any reason.
 */
export async function* readSSE(
  body: ReadableStream<Uint8Array>,
  signal?: AbortSignal,
): AsyncGenerator<unknown> {
  const reader = body.getReader()
  // A failed cancel must not replace the error that is already propagating.
  const cancel = () => reader.cancel().catch(() => {})
  signal?.addEventListener('abort', cancel)
  try {
    signal?.throwIfAborted()
    for await (const event of readEvents(reader, signal)) {
      const data = eventData(event)
      if (data === '[DONE]') return
      if (data !== '') yield parseData(data)
    }
  } finally {
    signal?.removeEventListener('abort', cancel)
    await cancel()
    reader.releaseLock()
  }
}
