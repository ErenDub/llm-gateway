import { fireEvent, screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import { queryClient } from '@/api/queryClient'
import { getAdminToken } from '@/auth/adminToken'
import { savePlaygroundKey } from '@/auth/playgroundKey'
import { PlaygroundPage } from '@/pages/playground'
import {
  ADMIN_TOKEN,
  CATALOG,
  CATALOG_URL,
  CHAT_URL,
  chatReply,
  errorResponse,
  gateway,
  PLAYGROUND_KEY as KEY,
  REQUEST_URL,
  requestDetail,
} from '@/test/handlers'
import { renderWithProviders } from '@/test/render'
import { overrideHandlers } from '@/test/server'

afterEach(() => queryClient.clear())

/** The shared catalog, unless the test needs other aliases. */
function renderPage(data = CATALOG.data) {
  overrideHandlers(http.get(CATALOG_URL, () => HttpResponse.json({ data })))
  return renderWithProviders(<PlaygroundPage />)
}

const FAST_DESCRIPTION = CATALOG.data[1].description

const sendButton = () =>
  screen.getByRole<HTMLButtonElement>('button', { name: 'Send' })
const field = (label: string | RegExp) => screen.getByLabelText(label)

function type(label: string | RegExp, value: string): void {
  fireEvent.change(field(label), { target: { value } })
}

// jsdom lacks what Radix uses to place the select list and the tooltip.
beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn()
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

async function expectBlocked(reason: string): Promise<void> {
  expect(sendButton().disabled).toBe(true)
  fireEvent.focus(sendButton().parentElement!)
  expect((await screen.findByRole('tooltip')).textContent).toBe(reason)
  fireEvent.blur(sendButton().parentElement!)
}

describe('API key', () => {
  it('cannot send without one, and links to the keys page', async () => {
    renderPage()
    await screen.findByText(FAST_DESCRIPTION)
    type('User message', 'Hello')

    expect(sendButton().disabled).toBe(true)
    expect(
      screen.getByRole('link', { name: 'API keys page' }).getAttribute('href'),
    ).toBe('/keys')
  })

  it('shows a key from sessionStorage, masked', () => {
    sessionStorage.setItem('llm-gateway.playgroundKey', KEY)
    renderPage()

    expect(screen.getByText('gw_aB3x…6UI')).toBeTruthy()
    expect(document.body.innerHTML).not.toContain(KEY)
  })

  it('takes a pasted key and then shows it masked', async () => {
    renderPage()
    const input = field('API key') as HTMLInputElement
    expect(input.type).toBe('password')
    expect(
      screen.getByRole('link', { name: 'API keys page' }).getAttribute('href'),
    ).toBe('/keys')

    fireEvent.click(screen.getByRole('button', { name: 'Show key' }))
    expect(input.type).toBe('text')

    type('API key', ` ${KEY} `)
    expect(document.body.innerHTML).not.toContain(KEY)
    fireEvent.click(screen.getByRole('button', { name: 'Use key' }))

    expect(screen.getByText('gw_aB3x…6UI')).toBeTruthy()
    expect(sessionStorage.getItem('llm-gateway.playgroundKey')).toBe(KEY)
    expect(screen.queryByLabelText('API key')).toBeNull()
  })

  it('can change or clear a saved key', () => {
    savePlaygroundKey(KEY)
    renderPage()

    fireEvent.click(screen.getByRole('button', { name: 'Change' }))
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.getByText('gw_aB3x…6UI')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
    expect(field('API key')).toBeTruthy()
    expect(sessionStorage.length).toBe(0)
  })
})

describe('Model', () => {
  it('lists the aliases, defaulting to fast-chat with its chain', async () => {
    renderPage()

    expect(await screen.findByText(FAST_DESCRIPTION)).toBeTruthy()
    expect(screen.getByRole('combobox').textContent).toBe('fast-chat')
    expect(screen.getByText('gemma → qwen-flash → nemotron')).toBeTruthy()
    fireEvent.keyDown(screen.getByRole('combobox'), { key: 'ArrowDown' })
    expect(
      screen.getAllByRole('option').map((option) => option.textContent),
    ).toEqual(['smart-chat', 'fast-chat'])
  })

  it('falls back to the first alias and lets you pick another', async () => {
    const [smart, fast] = CATALOG.data
    renderPage([smart, { ...fast, name: 'other-chat' }])
    expect(await screen.findByText(smart.description)).toBeTruthy()

    fireEvent.keyDown(screen.getByRole('combobox'), { key: 'ArrowDown' })
    fireEvent.keyDown(screen.getByRole('option', { name: 'other-chat' }), {
      key: 'Enter',
    })

    expect(await screen.findByText(FAST_DESCRIPTION)).toBeTruthy()
  })

  it('shows loading, then an error that can be retried', async () => {
    let fail = true
    overrideHandlers(
      http.get(CATALOG_URL, () =>
        fail
          ? errorResponse(500, 'Catalog broke.')
          : HttpResponse.json(CATALOG),
      ),
    )
    renderWithProviders(<PlaygroundPage />)
    expect(screen.getByRole('status').textContent).toBe('Loading models…')

    expect(await screen.findByText('Catalog broke.')).toBeTruthy()
    fail = false
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))

    expect(await screen.findByText(FAST_DESCRIPTION)).toBeTruthy()
  })
})

describe('Parameters', () => {
  it.each([
    ['Temperature', '2.1'],
    ['Temperature', '-0.1'],
    ['Temperature', '0.75'],
    ['Temperature', ''],
    ['Max tokens', '0'],
    ['Max tokens', '4097'],
    ['Max tokens', '1.5'],
    ['Max tokens', ''],
  ])('rejects %s "%s"', (label, value) => {
    renderPage()

    type(label, value)

    expect(field(label).getAttribute('aria-invalid')).toBe('true')
    expect(screen.getByRole('alert').textContent).toMatch(/from .* to /)
  })

  it.each([
    ['Temperature', '0'],
    ['Temperature', '2'],
    ['Temperature', '1.3'],
    ['Max tokens', '1'],
    ['Max tokens', '4096'],
  ])('accepts %s "%s"', (label, value) => {
    renderPage()

    type(label, value)

    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('starts at 0.7 and 512', () => {
    renderPage()

    expect((field('Temperature') as HTMLInputElement).value).toBe('0.7')
    expect((field('Max tokens') as HTMLInputElement).value).toBe('512')
  })
})

describe('Send button', () => {
  it('says why it is disabled until everything is filled in', async () => {
    renderPage()
    await expectBlocked('Add an API key to send.')

    type('API key', KEY)
    fireEvent.click(screen.getByRole('button', { name: 'Use key' }))
    await screen.findByText(FAST_DESCRIPTION)
    await expectBlocked('Write a user message.')

    type('User message', '   ')
    await expectBlocked('Write a user message.')

    type('User message', 'Hello')
    expect(sendButton().disabled).toBe(false)

    type('Max tokens', '0')
    await expectBlocked('Fix the temperature or max tokens.')
  })

  it('is disabled without a model', async () => {
    savePlaygroundKey(KEY)
    renderPage([])
    type('User message', 'Hello')

    expect(await screen.findByText('No model aliases')).toBeTruthy()
    await expectBlocked('Choose a model.')
  })
})

async function renderReady(client?: typeof queryClient): Promise<void> {
  savePlaygroundKey(KEY)
  renderWithProviders(<PlaygroundPage />, client)
  await screen.findByText(FAST_DESCRIPTION)
  fireEvent.click(screen.getByRole('switch', { name: 'Stream response' }))
  type('User message', 'Hello')
}

/** Answer the next chat request, and serve the record that goes with it. */
function replyWith(response: () => Response, attempts = 1): void {
  overrideHandlers(
    http.post(CHAT_URL, response),
    http.get(REQUEST_URL, () => HttpResponse.json(requestDetail(attempts))),
  )
}

/** The value shown next to a term, e.g. "Cost". */
async function stat(term: string): Promise<string | null | undefined> {
  const label = await screen.findByText(term, { selector: 'dt' })
  return label.nextElementSibling?.textContent
}

describe('Sending', () => {
  it('sends the form with the playground key and shows the result', async () => {
    await renderReady()
    type(/System message/, 'Be brief.')
    type('Temperature', '1.2')
    type('Max tokens', '64')

    fireEvent.click(sendButton())

    expect(await screen.findByText('Hello there.')).toBeTruthy()
    expect(gateway.chatRequests).toEqual([
      {
        authorization: `Bearer ${KEY}`,
        body: {
          model: 'fast-chat',
          messages: [
            { role: 'system', content: 'Be brief.' },
            { role: 'user', content: 'Hello' },
          ],
          temperature: 1.2,
          max_tokens: 64,
          stream: false,
        },
      },
    ])
    expect(await screen.findByText('google via kodikrouter')).toBeTruthy()
    expect(screen.getByText(/Served by/).textContent).toBe(
      'Served by fast-chat.gemma',
    )
    expect(screen.getByText('1 attempt')).toBeTruthy()
    expect(await stat('Input tokens')).toBe('1,234')
    expect(await stat('Output tokens')).toBe('56')
    expect(await stat('Cost')).toBe('$0.00001568')
    expect(await stat('Server latency')).toBe('842 ms')
    expect(await stat('Client latency')).toMatch(/^\d+ ms$|^\d+\.\d\d s$/)
  })

  it('leaves out an empty system message', async () => {
    await renderReady()

    fireEvent.click(sendButton())

    await screen.findByText('Hello there.')
    expect(gateway.chatRequests[0].body.messages).toEqual([
      { role: 'user', content: 'Hello' },
    ])
  })

  it.each([{ metaKey: true }, { ctrlKey: true }])(
    'sends on Enter with %j',
    async (modifier) => {
      await renderReady()

      fireEvent.keyDown(screen.getByLabelText('User message'), {
        key: 'Enter',
        ...modifier,
      })

      await screen.findByText('Hello there.')
      expect(gateway.chatRequests).toHaveLength(1)
    },
  )

  it('shows that the gateway fell back, and what failed', async () => {
    replyWith(() => chatReply({ attempts: 2 }), 2)
    await renderReady()

    fireEvent.click(sendButton())

    expect(await screen.findByText('fell back after 1 failure')).toBeTruthy()
    const list = (await screen.findByText('Attempts')).closest('details')!
    const [, failed, served] = within(list).getAllByRole('row', {
      hidden: true,
    })
    expect(failed.textContent).toContain('Injectedhttp: status 503')
    expect(failed.className).toContain('text-destructive')
    expect(served.className).not.toContain('text-destructive')
  })

  it('explains a reply with no text', async () => {
    replyWith(() => chatReply({ content: null }))
    await renderReady()

    fireEvent.click(sendButton())

    expect(await screen.findByText(/^No text returned/)).toBeTruthy()
  })

  it('warns when the reply stopped at max tokens', async () => {
    replyWith(() => chatReply({ finishReason: 'length' }))
    await renderReady()

    fireEvent.click(sendButton())

    expect(await screen.findByText('Stopped at max tokens')).toBeTruthy()
  })

  it('keeps the admin signed in when the key is rejected', async () => {
    overrideHandlers(
      http.post(CHAT_URL, () =>
        errorResponse(401, 'Invalid API key.', null, 'invalid_api_key'),
      ),
    )
    // The app's client, whose global handler can sign the admin out.
    await renderReady(queryClient)

    fireEvent.click(sendButton())

    expect(
      await screen.findByText('This API key is invalid or revoked'),
    ).toBeTruthy()
    expect(getAdminToken()).toBe(ADMIN_TOKEN)
  })

  it('says when the gateway could not use its upstream account', async () => {
    const message = 'The gateway could not authenticate with the upstream.'
    overrideHandlers(
      http.post(CHAT_URL, () =>
        errorResponse(502, message, null, 'upstream_auth_error'),
      ),
    )
    await renderReady()

    fireEvent.click(sendButton())

    expect(
      await screen.findByText("The gateway couldn't use its upstream account"),
    ).toBeTruthy()
    expect(screen.getByText(message)).toBeTruthy()
  })
})
