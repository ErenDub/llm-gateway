import { QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { afterEach, describe, expect, it } from 'vitest'
import { MemoryRouter } from 'react-router'

import { queryClient } from '@/api/queryClient'
import { getAdminToken, setAdminToken } from '@/auth/adminToken'
import { savePlaygroundKey } from '@/auth/playgroundKey'
import { TooltipProvider } from '@/components/ui/tooltip'
import { apiBaseUrl } from '@/config'
import { PlaygroundPage } from '@/pages/PlaygroundPage'
import { ADMIN_TOKEN, errorResponse } from '@/test/handlers'
import { overrideHandlers } from '@/test/server'

afterEach(() => queryClient.clear())

interface Failure {
  status: number
  code?: string
  param?: string
}

function failure({ status, code, param }: Failure) {
  const error = {
    message: 'Gateway says no.',
    type: 'some_error',
    param: param ?? null,
    code: code ?? null,
  }
  return HttpResponse.json(
    { error },
    { status, headers: { 'X-Request-Id': 'req-9' } },
  )
}

const injected = (no: number) => ({
  attempt_no: no,
  deployment: `fast-chat.d${no}`,
  provider: 'kodikrouter',
  model_id: `vendor/d${no}`,
  status_code: 503,
  error: 'injected: status 503',
  latency_ms: 1,
  created_at: '2026-01-01T00:00:00Z',
})

/** Uses the app's query client, so its global 401 handling is in play. */
async function sendAndFail(chat: () => Response): Promise<HTMLElement> {
  overrideHandlers(
    http.get(`${apiBaseUrl}/admin/catalog`, () =>
      HttpResponse.json({
        data: [{ name: 'fast-chat', description: 'Fast', deployments: [] }],
      }),
    ),
    http.post(`${apiBaseUrl}/v1/chat/completions`, chat),
    http.get(`${apiBaseUrl}/admin/requests/req-9`, () =>
      HttpResponse.json({
        id: 'req-9',
        final_deployment: null,
        input_tokens: 0,
        output_tokens: 0,
        cost: '0.00000000',
        latency_ms: 3,
        ttft_ms: null,
        attempts_count: 3,
        attempts: [1, 2, 3].map(injected),
      }),
    ),
  )
  setAdminToken(ADMIN_TOKEN)
  savePlaygroundKey('gw_aB3x0123456789abcdefghij6UI')
  render(
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <MemoryRouter>
          <PlaygroundPage />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  )
  await screen.findByText('Fast')
  fireEvent.change(screen.getByLabelText('User message'), {
    target: { value: 'Hello' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Send' }))
  return screen.findByRole('alert')
}

describe('ChatErrorPanel', () => {
  it.each<[Failure, string]>([
    [{ status: 401 }, 'This API key is invalid or revoked'],
    [{ status: 404, code: 'model_not_found' }, 'Unknown model'],
    [{ status: 404 }, 'Request failed'],
    [{ status: 400 }, 'The request was rejected'],
    [{ status: 429 }, 'Rate limited upstream'],
    [
      { status: 502, code: 'upstream_auth_error' },
      "The gateway couldn't use its upstream account",
    ],
    [
      { status: 502, code: 'upstream_insufficient_credits' },
      "The gateway couldn't use its upstream account",
    ],
    [{ status: 502, code: 'upstream_error' }, 'Request failed'],
    [{ status: 504, code: 'upstream_timeout' }, 'The upstream timed out'],
  ])('titles %j as "%s"', async (details, title) => {
    const panel = within(await sendAndFail(() => failure(details)))

    expect(panel.getByText(title)).toBeTruthy()
    expect(panel.getByText('Gateway says no.')).toBeTruthy()
    const code = details.code ? ` · ${details.code}` : ''
    expect(panel.getByText(`HTTP ${details.status}${code}`)).toBeTruthy()
    expect(panel.getByText('req-9')).toBeTruthy()
  })

  it('names the rejected parameter', async () => {
    const panel = await sendAndFail(() =>
      failure({ status: 400, param: 'temperature' }),
    )

    expect(panel.textContent).toContain('Parameter: temperature')
  })

  it('says the client key is fine when the upstream account fails', async () => {
    const panel = await sendAndFail(() =>
      failure({ status: 502, code: 'upstream_auth_error' }),
    )

    expect(panel.textContent).toContain('Your API key is fine')
  })

  it('reports an unreachable gateway without a status or ID', async () => {
    const panel = await sendAndFail(() => HttpResponse.error())

    expect(panel.textContent).toContain('Cannot reach the gateway')
    expect(panel.textContent).toContain(apiBaseUrl)
    expect(panel.textContent).not.toContain('HTTP ')
    expect(panel.textContent).not.toContain('Request ID')
  })

  it('shows every failed attempt', async () => {
    await sendAndFail(() => failure({ status: 502, code: 'upstream_error' }))

    const summary = await screen.findByText('Attempts')
    expect(summary.closest('details')!.open).toBe(true)
    expect(screen.getAllByText('injected: status 503')).toHaveLength(3)
  })

  it('keeps the admin signed in after a 401 on the playground key', async () => {
    await sendAndFail(() =>
      errorResponse(401, 'Invalid API key provided.'),
    )

    expect(getAdminToken()).toBe(ADMIN_TOKEN)
  })

  it('offers to change a rejected key', async () => {
    await sendAndFail(() => failure({ status: 401 }))

    // The actions sit below the alert, not inside it.
    fireEvent.click(screen.getByRole('button', { name: 'Change key' }))

    expect(document.activeElement).toBe(screen.getByLabelText('API key'))
  })
})
