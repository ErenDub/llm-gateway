import { fireEvent, screen, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import { queryClient } from '@/api/queryClient'
import { getAdminToken } from '@/auth/adminToken'
import { savePlaygroundKey } from '@/auth/playgroundKey'
import { PlaygroundPage } from '@/pages/playground'
import {
  ADMIN_TOKEN,
  CATALOG,
  CHAT_URL,
  errorResponse,
  gateway,
  PLAYGROUND_KEY,
  REQUEST_ID,
  REQUEST_URL,
  requestDetail,
} from '@/test/handlers'
import { renderWithProviders } from '@/test/render'
import { overrideHandlers } from '@/test/server'

const EVENT_DELAY_MS = 5
const DEPLOYMENT = CATALOG.data[1].deployments[0].name

// jsdom lacks what Radix uses to place the tooltip.
beforeAll(() => {
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    },
  )
})

afterAll(() => vi.unstubAllGlobals())
afterEach(() => queryClient.clear())

/** A KodikRouter chunk as the gateway relays it: OpenAI fields, public alias. */
function chunk(content: string, finishReason: string | null = null) {
  return {
    id: 'gen-1765450001-QrStUvWxYzAbCdEf',
    object: 'chat.completion.chunk',
    created: 1765450001,
    model: 'fast-chat',
    choices: [
      {
        index: 0,
        delta: { role: 'assistant', content },
        finish_reason: finishReason,
        logprobs: null,
      },
    ],
    system_fingerprint: 'fp_560af6e559',
  }
}

// The last chunk repeats the finish choice and adds the token counts.
const USAGE_CHUNK = {
  ...chunk('', 'stop'),
  usage: {
    prompt_tokens: 9,
    completion_tokens: 9,
    total_tokens: 18,
    prompt_tokens_details: { cached_tokens: 0, audio_tokens: 0 },
    completion_tokens_details: { reasoning_tokens: 0, image_tokens: 0 },
  },
}

const DONE = '[DONE]'
const FIRST_TOKENS = [chunk('Hello'), chunk(' there')]
const LAST_EVENTS = [
  chunk(', friend.'),
  chunk('', 'stop'),
  USAGE_CHUNK,
  DONE,
]

const pause = () =>
  new Promise((resolve) => setTimeout(resolve, EVENT_DELAY_MS))

function encode(event: object | string): Uint8Array {
  const data = typeof event === 'string' ? event : JSON.stringify(event)
  return new TextEncoder().encode(`data: ${data}\n\n`)
}

/**
 * Answer the next chat request with a stream the test feeds. `send` enqueues
 * events with a short delay before each.
 */
function streamReply() {
  let controller: ReadableStreamDefaultController<Uint8Array>
  const body = new ReadableStream<Uint8Array>({
    start: (created) => {
      controller = created
    },
  })
  const signals: AbortSignal[] = []
  overrideHandlers(
    http.post(CHAT_URL, async ({ request }) => {
      signals.push(request.signal)
      gateway.chatRequests.push({
        authorization: request.headers.get('Authorization'),
        body: (await request.clone().json()) as never,
      })
      return new HttpResponse(body, {
        headers: {
          'Content-Type': 'text/event-stream',
          'X-Gateway-Deployment': DEPLOYMENT,
          'X-Gateway-Attempts': '1',
          'X-Request-Id': REQUEST_ID,
        },
      })
    }),
  )

  async function send(...events: (object | string)[]): Promise<void> {
    for (const event of events) {
      await pause()
      controller.enqueue(encode(event))
    }
  }

  return { signals, send, close: () => controller.close() }
}

async function renderReady(client?: typeof queryClient) {
  savePlaygroundKey(PLAYGROUND_KEY)
  const view = renderWithProviders(<PlaygroundPage />, client)
  await screen.findByText(CATALOG.data[1].description)
  fireEvent.change(screen.getByLabelText('User message'), {
    target: { value: 'Hello' },
  })
  return view
}

const click = (name: string) =>
  fireEvent.click(screen.getByRole('button', { name }))
const toggle = () => screen.getByRole('switch', { name: 'Stream response' })
const output = () => screen.getByRole('region', { name: 'Response text' })

/** The value shown next to a term, e.g. "Cost". */
const stat = (term: string) =>
  screen.getByText(term, { selector: 'dt' }).nextElementSibling?.textContent

describe('streaming', () => {
  it('is on by default and asks for usage with the playground key', async () => {
    const reply = streamReply()
    await renderReady()
    expect(toggle().getAttribute('aria-checked')).toBe('true')

    click('Send')
    await reply.send(...FIRST_TOKENS, ...LAST_EVENTS)
    await screen.findByRole('button', { name: 'Send' })

    expect(gateway.chatRequests).toHaveLength(1)
    expect(gateway.chatRequests[0].authorization).toBe(
      `Bearer ${PLAYGROUND_KEY}`,
    )
    expect(gateway.chatRequests[0].body).toMatchObject({
      model: 'fast-chat',
      stream: true,
      stream_options: { include_usage: true },
    })
  })

  it('shows the text as it arrives, with the deployment', async () => {
    const reply = streamReply()
    await renderReady()

    click('Send')
    await reply.send(...FIRST_TOKENS)

    await waitFor(() => expect(output().textContent).toBe('Hello there'))
    expect(screen.getByText(DEPLOYMENT)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Stop' })).toBeTruthy()

    await reply.send(...LAST_EVENTS)

    await waitFor(() =>
      expect(output().textContent).toBe('Hello there, friend.'),
    )
  })

  it('polls for the record after [DONE] and shows its cost', async () => {
    const reply = streamReply()
    let lookups = 0
    overrideHandlers(
      http.get(REQUEST_URL, () => {
        lookups += 1
        if (lookups === 1) return errorResponse(404, 'Request not found.')
        return HttpResponse.json(requestDetail())
      }),
    )
    await renderReady()

    click('Send')
    await reply.send(...FIRST_TOKENS)
    await screen.findByText(DEPLOYMENT)
    expect(lookups).toBe(0)
    await reply.send(...LAST_EVENTS)

    expect(await screen.findByText('$0.00001568')).toBeTruthy()
    expect(lookups).toBe(2)
    expect(stat('Input tokens')).toBe('1,234')
    expect(stat('Output tokens')).toBe('56')
  })

  it('stops on request, keeping the partial text', async () => {
    const reply = streamReply()
    await renderReady()
    click('Send')
    await reply.send(...FIRST_TOKENS)
    await waitFor(() => expect(output().textContent).toBe('Hello there'))

    click('Stop')

    expect(screen.getByText('Stopped by you')).toBeTruthy()
    await waitFor(() => expect(reply.signals[0].aborted).toBe(true))
    expect(output().textContent).toBe('Hello there')
    expect(screen.queryByText('The stream ended unexpectedly')).toBeNull()
    expect(screen.getByRole('button', { name: 'Send' })).toBeTruthy()
  })

  it('warns when the stream ends without a finish reason', async () => {
    const reply = streamReply()
    await renderReady()
    click('Send')

    await reply.send(...FIRST_TOKENS)
    reply.close()

    expect(
      await screen.findByText('The stream ended unexpectedly'),
    ).toBeTruthy()
    expect(output().textContent).toBe('Hello there')
  })

  it('keeps the partial text when the stream ends with an error event', async () => {
    const reply = streamReply()
    const message = 'The upstream failed mid-stream: The read timed out'
    overrideHandlers(
      http.get(REQUEST_URL, () =>
        HttpResponse.json({
          ...requestDetail(),
          stream: true,
          error_type: 'stream_interrupted',
          usage_estimated: true,
        }),
      ),
    )
    await renderReady()
    click('Send')

    // No [DONE] after it: the reader closes the stream on reading the error.
    await reply.send(...FIRST_TOKENS, {
      error: {
        message,
        type: 'server_error',
        param: null,
        code: 'upstream_timeout',
      },
    })

    expect(
      await screen.findByText(`${message} (upstream_timeout)`),
    ).toBeTruthy()
    expect(screen.getByText('The stream ended unexpectedly')).toBeTruthy()
    expect(output().textContent).toBe('Hello there')
    // The meta panel still loads the record.
    expect(await screen.findByText('$0.00001568')).toBeTruthy()
    expect(stat('Input tokens')).toBe('≈1,234 estimated')
    expect(stat('Output tokens')).toBe('≈56 estimated')
    expect(screen.getByRole('button', { name: 'Send' })).toBeTruthy()
  })

  it('shows a rejected key as an error, not as a stream', async () => {
    overrideHandlers(
      http.post(CHAT_URL, () =>
        errorResponse(401, 'Invalid API key.', null, 'invalid_api_key'),
      ),
    )
    // The app's client, whose global handler can sign the admin out.
    await renderReady(queryClient)

    click('Send')

    expect(
      await screen.findByText('This API key is invalid or revoked'),
    ).toBeTruthy()
    expect(screen.queryByRole('region', { name: 'Response text' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Stop' })).toBeNull()
    expect(getAdminToken()).toBe(ADMIN_TOKEN)
  })

  it('does not stream with the toggle off', async () => {
    await renderReady()
    fireEvent.click(toggle())

    click('Send')

    expect(await screen.findByText('Hello there.')).toBeTruthy()
    expect(gateway.chatRequests[0].body.stream).toBe(false)
    expect(screen.queryByRole('region', { name: 'Response text' })).toBeNull()
  })

  it('aborts the request when the page is left', async () => {
    const reply = streamReply()
    const view = await renderReady()
    click('Send')
    await reply.send(...FIRST_TOKENS)
    await waitFor(() => expect(output().textContent).toBe('Hello there'))
    expect(reply.signals[0].aborted).toBe(false)

    view.unmount()

    await waitFor(() => expect(reply.signals[0].aborted).toBe(true))
  })
})
