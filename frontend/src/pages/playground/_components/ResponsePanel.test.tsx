import { fireEvent, screen } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { savePlaygroundKey } from '@/auth/playgroundKey'
import { apiBaseUrl } from '@/config'
import { PlaygroundPage } from '@/pages/playground'
import { errorResponse } from '@/test/handlers'
import { renderWithProviders } from '@/test/render'
import { overrideHandlers } from '@/test/server'

const CHAT_URL = `${apiBaseUrl}/v1/chat/completions`
const IDLE = 'Send a message to see the response here'
const NO_TEXT =
  'No text returned. The model may have spent all tokens on reasoning; try a higher max tokens.'

const writeText = vi.fn<(text: string) => Promise<void>>()
let sent: unknown[] = []

beforeEach(() => {
  sent = []
  writeText.mockReset().mockResolvedValue()
  Object.defineProperty(navigator, 'clipboard', {
    configurable: true,
    value: { writeText },
  })
})

afterEach(() => {
  Reflect.deleteProperty(navigator, 'clipboard')
})

function completion(content: string | null, finishReason = 'stop') {
  const message = { role: 'assistant', content }
  return HttpResponse.json({
    id: 'chatcmpl-1',
    model: 'fast-chat',
    choices: [{ index: 0, message, finish_reason: finishReason }],
  })
}

/** Answer each request with the next reply, recording what was sent. */
function replyWith(
  ...replies: (() => HttpResponse<never> | Promise<HttpResponse<never>>)[]
): void {
  overrideHandlers(
    http.get(`${apiBaseUrl}/admin/catalog`, () =>
      HttpResponse.json({
        data: [{ name: 'fast-chat', description: 'Fast', deployments: [] }],
      }),
    ),
    http.post(CHAT_URL, async ({ request }) => {
      sent.push(await request.json())
      return replies[sent.length - 1]()
    }),
  )
}

const reply =
  (content: string | null, finishReason?: string) => () =>
    completion(content, finishReason) as HttpResponse<never>

function type(label: RegExp | string, value: string): void {
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
}

async function renderReady(): Promise<void> {
  savePlaygroundKey('gw_aB3x0123456789abcdefghij6UI')
  renderWithProviders(<PlaygroundPage />)
  await screen.findByText('Fast')
  fireEvent.click(screen.getByRole('switch', { name: 'Stream response' }))
  type('User message', 'Hello')
}

function send(): void {
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
}

describe('sending', () => {
  it('posts the form without an empty system message', async () => {
    replyWith(reply('Hi'))
    await renderReady()
    expect(screen.getByText(IDLE)).toBeTruthy()
    type(/System message/, '  ')

    send()

    await screen.findByText('Hi')
    expect(sent).toEqual([
      {
        model: 'fast-chat',
        messages: [{ role: 'user', content: 'Hello' }],
        temperature: 0.7,
        max_tokens: 512,
        stream: false,
      },
    ])
  })

  it.each([/System message/, 'User message'])(
    'sends on Ctrl+Enter in %s',
    async (label) => {
      replyWith(reply('Hi'))
      await renderReady()
      type(/System message/, 'Be brief.')
      type('Temperature', '1.5')
      type('Max tokens', '64')

      fireEvent.keyDown(screen.getByLabelText(label), {
        key: 'Enter',
        ctrlKey: true,
      })

      await screen.findByText('Hi')
      expect(sent[0]).toMatchObject({
        messages: [
          { role: 'system', content: 'Be brief.' },
          { role: 'user', content: 'Hello' },
        ],
        temperature: 1.5,
        max_tokens: 64,
      })
    },
  )

  it('shows progress and blocks a second send while waiting', async () => {
    let release = () => {}
    const gate = new Promise<void>((resolve) => (release = resolve))
    replyWith(async () => {
      await gate
      return reply('Done')()
    })
    await renderReady()

    send()

    const button = await screen.findByRole<HTMLButtonElement>('button', {
      name: 'Sending…',
    })
    expect(button.disabled).toBe(true)
    expect(screen.getByRole('status').textContent).toBe(
      'Waiting for a response…',
    )
    expect(screen.getByText('0 s elapsed')).toBeTruthy()
    await screen.findByText('1 s elapsed', undefined, { timeout: 2000 })
    fireEvent.keyDown(screen.getByLabelText('User message'), {
      key: 'Enter',
      metaKey: true,
    })

    release()

    await screen.findByText('Done')
    expect(sent).toHaveLength(1)
    expect(screen.getByRole('button', { name: 'Send' })).toBeTruthy()
  })
})

describe('response', () => {
  it('keeps white space, and stays until the next send', async () => {
    replyWith(reply('line 1\n  line 2'), reply('second'))
    await renderReady()

    send()

    const text = await screen.findByText(/line 1/)
    expect(text.textContent).toBe('line 1\n  line 2')
    expect(text.className).toContain('whitespace-pre-wrap')
    expect(screen.getByText('stop')).toBeTruthy()

    type('User message', 'Again')
    expect(screen.getByText(/line 1/)).toBeTruthy()

    send()
    await screen.findByText('second')
    expect(screen.queryByText(/line 1/)).toBeNull()
  })

  it('warns when the reply was cut off', async () => {
    replyWith(reply('Partial', 'length'))
    await renderReady()

    send()

    expect(await screen.findByText('Stopped at max tokens')).toBeTruthy()
  })

  it.each([null, ''])('explains a reply with content %j', async (content) => {
    replyWith(reply(content, 'length'))
    await renderReady()

    send()

    expect(await screen.findByText(NO_TEXT)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Copy response' })).toBeNull()
  })

  it('copies the text', async () => {
    replyWith(reply('Copy me'))
    await renderReady()
    send()

    fireEvent.click(
      await screen.findByRole('button', { name: 'Copy response' }),
    )

    expect(await screen.findByRole('button', { name: 'Copied ✓' })).toBeTruthy()
    expect(writeText).toHaveBeenCalledWith('Copy me')
  })

  it('says so when copying fails', async () => {
    writeText.mockRejectedValue(new Error('denied'))
    replyWith(reply('Copy me'))
    await renderReady()
    send()

    fireEvent.click(
      await screen.findByRole('button', { name: 'Copy response' }),
    )

    expect(await screen.findByText(/Could not copy/)).toBeTruthy()
  })

  it('shows a failure and can try again', async () => {
    replyWith(
      () => errorResponse(502, 'All deployments failed.') as HttpResponse<never>,
      reply('Recovered'),
    )
    await renderReady()
    send()

    expect(await screen.findByText('All deployments failed.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))

    await screen.findByText('Recovered')
    expect(sent[1]).toEqual(sent[0])
  })
})
