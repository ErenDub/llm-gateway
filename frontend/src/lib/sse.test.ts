import { describe, expect, it, vi } from 'vitest'

import { readSSE, StreamError } from './sse'

const encoder = new TextEncoder()

/** A stream that delivers each chunk as a separate read. */
function streamOf(...chunks: (string | Uint8Array)[]) {
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(
          typeof chunk === 'string' ? encoder.encode(chunk) : chunk,
        )
      }
      controller.close()
    },
  })
}

/** A stream that stays open after its chunks, so cancelling it is observable. */
function openStream(...chunks: string[]) {
  const cancel = vi.fn()
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
    },
    cancel,
  })
  return { body, cancel }
}

async function collect(body: ReadableStream<Uint8Array>) {
  const events: unknown[] = []
  for await (const event of readSSE(body)) events.push(event)
  return events
}

describe('readSSE', () => {
  it('yields the parsed data of each event', async () => {
    const body = streamOf('data: {"n":1}\n\ndata:{"n":2}\n\n')

    expect(await collect(body)).toEqual([{ n: 1 }, { n: 2 }])
  })

  it('joins the data lines of one event and ignores other fields', async () => {
    const body = streamOf(
      'event: message\nid: 7\nretry: 100\ndata: {"a":1,\ndata: "b":2}\n\n',
    )

    expect(await collect(body)).toEqual([{ a: 1, b: 2 }])
  })

  it('reassembles an event split across chunks in the middle of a line', async () => {
    const body = streamOf('data: {"text":"hel', 'lo"}\n', '\n')

    expect(await collect(body)).toEqual([{ text: 'hello' }])
  })

  it('decodes a character whose bytes are split across chunks', async () => {
    const bytes = encoder.encode('data: {"text":"გამარჯობა"}\n\n')
    // One byte into the first Georgian letter, which is three bytes long.
    const middle = encoder.encode('data: {"text":"').length + 1
    const body = streamOf(bytes.slice(0, middle), bytes.slice(middle))

    expect(await collect(body)).toEqual([{ text: 'გამარჯობა' }])
  })

  it('accepts CRLF line endings, even split between chunks', async () => {
    const body = streamOf('data: {"n":1}\r\n\r', '\ndata: {"n":2}\r\n\r\n')

    expect(await collect(body)).toEqual([{ n: 1 }, { n: 2 }])
  })

  it('skips comment lines and events without data', async () => {
    const body = streamOf(
      ': keep-alive\n\ndata: {"n":1}\n: inside an event\n\n\n\ndata:\n\n',
    )

    expect(await collect(body)).toEqual([{ n: 1 }])
  })

  it('stops at [DONE] and cancels the rest of the stream', async () => {
    const { body, cancel } = openStream(
      'data: {"n":1}\n\ndata: [DONE]\n\ndata: {"n":2}\n\n',
    )

    expect(await collect(body)).toEqual([{ n: 1 }])
    expect(cancel).toHaveBeenCalledOnce()
    expect(body.locked).toBe(false)
  })

  it('throws with a short preview on invalid JSON', async () => {
    const body = streamOf(`data: {oops ${'x'.repeat(500)}\n\n`)

    const error = await collect(body).catch((e: unknown) => e)

    expect(error).toBeInstanceOf(Error)
    expect((error as Error).message).toContain('{oops')
    expect((error as Error).message.length).toBeLessThan(200)
  })

  it('throws StreamError for an error event', async () => {
    const body = streamOf(
      'data: {"error":{"message":"Upstream died","code":"upstream_error"}}\n\n',
    )

    const error = await collect(body).catch((e: unknown) => e)

    expect(error).toBeInstanceOf(StreamError)
    expect(error).toMatchObject({
      message: 'Upstream died',
      code: 'upstream_error',
    })
  })

  it('keeps a numeric error code as a string', async () => {
    const body = streamOf('data: {"error":{"message":"Slow","code":429}}\n\n')

    await expect(collect(body)).rejects.toMatchObject({ code: '429' })
  })

  it('cancels the reader when the consumer breaks out early', async () => {
    const { body, cancel } = openStream('data: {"n":1}\n\ndata: {"n":2}\n\n')

    for await (const event of readSSE(body)) {
      expect(event).toEqual({ n: 1 })
      break
    }

    expect(cancel).toHaveBeenCalledOnce()
    expect(body.locked).toBe(false)
  })

  it('rejects with AbortError when aborted while waiting for data', async () => {
    const { body, cancel } = openStream('data: {"n":1}\n\n')
    const controller = new AbortController()
    const events = readSSE(body, controller.signal)
    await events.next()

    const pending = events.next()
    controller.abort()

    await expect(pending).rejects.toMatchObject({ name: 'AbortError' })
    expect(cancel).toHaveBeenCalledOnce()
    expect(body.locked).toBe(false)
  })

  it('yields nothing more once aborted, even if already buffered', async () => {
    const { body } = openStream('data: {"n":1}\n\ndata: {"n":2}\n\n')
    const controller = new AbortController()
    const events = readSSE(body, controller.signal)
    await events.next()

    controller.abort()

    await expect(events.next()).rejects.toMatchObject({ name: 'AbortError' })
  })
})
