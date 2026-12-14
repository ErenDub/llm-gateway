import { fireEvent, screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { RequestDetail } from '@/api/client'
import { savePlaygroundKey } from '@/auth/playgroundKey'
import { apiBaseUrl } from '@/config'
import { PlaygroundPage } from '@/pages/playground'
import { errorResponse } from '@/test/handlers'
import { renderWithProviders } from '@/test/render'
import { overrideHandlers } from '@/test/server'

const KEY = 'gw_aB3x0123456789abcdefghij6UI'
const UNAVAILABLE = 'Usage record not available'

const writeText = vi.fn<(text: string) => Promise<void>>()

beforeEach(() => {
  writeText.mockReset().mockResolvedValue()
  Object.defineProperty(navigator, 'clipboard', {
    configurable: true,
    value: { writeText },
  })
})

afterEach(() => {
  Reflect.deleteProperty(navigator, 'clipboard')
})

type Attempt = RequestDetail['attempts'][number]

function attempt(no: number, name: string, error: string | null): Attempt {
  return {
    attempt_no: no,
    deployment: `fast-chat.${name}`,
    provider: 'kodikrouter',
    model_id: `vendor-${name}/${name}-model`,
    status_code: error ? 503 : null,
    error,
    latency_ms: no * 10,
    created_at: '2026-01-01T00:00:00Z',
  }
}

const FAILED = attempt(1, 'gemma', 'http: injected: status 503')
const SERVED = attempt(2, 'qwen', null)

function detail(overrides: Partial<RequestDetail> = {}): RequestDetail {
  return {
    id: 'req-1',
    created_at: '2026-01-01T00:00:00Z',
    api_key: { id: 'key-1', name: 'k', prefix: 'gw_aB3x' },
    alias: 'fast-chat',
    final_deployment: SERVED.deployment,
    provider: 'kodikrouter',
    stream: false,
    status_code: 200,
    error_type: null,
    error_message: null,
    input_tokens: 1234,
    output_tokens: 56,
    cost: '0.00001568',
    latency_ms: 420,
    ttft_ms: null,
    cancelled: false,
    usage_estimated: false,
    attempts_count: 2,
    attempts: [FAILED, SERVED],
    ...overrides,
  }
}

const HEADERS = {
  'X-Gateway-Deployment': SERVED.deployment,
  'X-Gateway-Attempts': '2',
  'X-Request-Id': 'req-1',
}

const success = () =>
  HttpResponse.json(
    {
      id: 'c1',
      model: 'fast-chat',
      choices: [
        {
          index: 0,
          message: { role: 'assistant', content: 'Hi' },
          finish_reason: 'stop',
        },
      ],
    },
    { headers: HEADERS },
  )

async function send(
  chat: () => Response,
  record: () => Response | Promise<Response>,
): Promise<void> {
  overrideHandlers(
    http.get(`${apiBaseUrl}/admin/catalog`, () =>
      HttpResponse.json({
        data: [{ name: 'fast-chat', description: 'Fast', deployments: [] }],
      }),
    ),
    http.post(`${apiBaseUrl}/v1/chat/completions`, chat),
    http.get(`${apiBaseUrl}/admin/requests/req-1`, record),
  )
  savePlaygroundKey(KEY)
  renderWithProviders(<PlaygroundPage />)
  await screen.findByText('Fast')
  fireEvent.click(screen.getByRole('switch', { name: 'Stream response' }))
  fireEvent.change(screen.getByLabelText('User message'), {
    target: { value: 'Hello' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
}

/** The value shown next to a term, e.g. "Cost". */
function value(term: string): string | null | undefined {
  return screen.getByText(term, { selector: 'dt' }).nextElementSibling
    ?.textContent
}

describe('ResponseMeta after a success', () => {
  it('shows who served it and what it used', async () => {
    await send(success, () => HttpResponse.json(detail()))

    expect(await screen.findByText('vendor-qwen via kodikrouter')).toBeTruthy()
    expect(screen.getByText(/Served by/).textContent).toBe(
      'Served by fast-chat.qwen',
    )
    expect(screen.getByText('2 attempts')).toBeTruthy()
    expect(screen.getByText('fell back after 1 failure')).toBeTruthy()
    expect(value('Input tokens')).toBe('1,234')
    expect(value('Output tokens')).toBe('56')
    expect(value('Cost')).toBe('$0.00001568')
    expect(value('Server latency')).toBe('420 ms')
    expect(value('Client latency')).toMatch(/ms|s$/)
    expect(screen.queryByText('Time to first token')).toBeNull()
    expect(screen.getByText('req-1')).toBeTruthy()
    expect(screen.queryByText(UNAVAILABLE)).toBeNull()
  })

  it('lists the attempts, failures in red and the success in green', async () => {
    await send(success, () => HttpResponse.json(detail({ ttft_ms: 90 })))

    const summary = await screen.findByText('Attempts')
    expect(summary.closest('details')!.open).toBe(false)
    const [, failed, served] = within(
      summary.closest('details')!,
    ).getAllByRole('row', { hidden: true })

    expect(failed.textContent).toContain('Injectedhttp: status 503')
    expect(failed.textContent).toContain('vendor-gemma/gemma-model')
    expect(failed.textContent).toContain('10 ms')
    expect(failed.className).toContain('text-destructive')
    expect(served.textContent).toContain('OK')
    expect(served.className).toContain('text-emerald')
    expect(value('Time to first token')).toBe('90 ms')
  })

  it('does not call a single attempt a fallback', async () => {
    const one = () =>
      HttpResponse.json(
        { id: 'c1', model: 'fast-chat', choices: [] },
        { headers: { ...HEADERS, 'X-Gateway-Attempts': '1' } },
      )

    await send(one, () => HttpResponse.json(detail({ attempts: [SERVED] })))

    expect(await screen.findByText('1 attempt')).toBeTruthy()
    expect(screen.queryByText(/fell back/)).toBeNull()
  })

  it('shows skeletons while the record loads', async () => {
    await send(success, () => new Promise<Response>(() => {}))

    await screen.findByText('Hi')
    const cost = screen.getByText('Cost', { selector: 'dt' }).nextElementSibling!
    expect(cost.querySelector('[data-slot="skeleton"]')).not.toBeNull()
    expect(screen.getByText('2 attempts')).toBeTruthy()
  })

  it.each([404, 500])(
    'still shows the headers when the record is a %i',
    async (status) => {
      await send(success, () => errorResponse(status, 'Nope.'))

      expect(
        await screen.findByText(UNAVAILABLE, undefined, { timeout: 3000 }),
      ).toBeTruthy()
      expect(screen.getByText(/Served by/).textContent).toBe(
        'Served by fast-chat.qwen',
      )
      expect(screen.getByText('2 attempts')).toBeTruthy()
      expect(value('Client latency')).toMatch(/ms|s$/)
      expect(screen.queryByText('Cost')).toBeNull()
    },
  )
})

describe('ResponseMeta after a failure', () => {
  const failure = () => {
    const response = errorResponse(502, 'All deployments failed.')
    response.headers.set('X-Gateway-Attempts', '2')
    response.headers.set('X-Request-Id', 'req-1')
    return response
  }

  it('shows the attempts and the request id once', async () => {
    await send(failure, () =>
      HttpResponse.json(
        detail({
          status_code: 502,
          final_deployment: null,
          provider: null,
          cost: '0.00000000',
          attempts: [FAILED, attempt(2, 'qwen', 'timeout')],
        }),
      ),
    )

    expect(await screen.findByText('$0.00')).toBeTruthy()
    expect(screen.getByText('No deployment served this request')).toBeTruthy()
    expect(screen.getByText('2 attempts')).toBeTruthy()
    expect(screen.getByText('none succeeded')).toBeTruthy()
    expect(screen.getAllByText('req-1')).toHaveLength(1)
    expect(value('Client latency')).toMatch(/ms|s$/)
  })
})

describe('Copy as curl', () => {
  it('copies the last request without the key', async () => {
    await send(success, () => HttpResponse.json(detail()))
    await screen.findByText('Hi')
    // Edits after sending must not change what is copied.
    fireEvent.change(screen.getByLabelText('User message'), {
      target: { value: 'Changed' },
    })

    fireEvent.click(screen.getByRole('button', { name: 'Copy as curl' }))

    await vi.waitFor(() => expect(writeText).toHaveBeenCalled())
    const [command] = writeText.mock.calls[0]
    expect(command).toContain(`${apiBaseUrl}/v1/chat/completions`)
    expect(command).toContain('Bearer $KEY')
    expect(command).toContain('"content":"Hello"')
    expect(command).not.toContain(KEY)
  })

  it('shows the command when it cannot be copied', async () => {
    writeText.mockRejectedValue(new Error('denied'))
    await send(success, () => HttpResponse.json(detail()))
    await screen.findByText('Hi')

    fireEvent.click(screen.getByRole('button', { name: 'Copy as curl' }))

    expect(await screen.findByText(/Bearer \$KEY/)).toBeTruthy()
  })
})
