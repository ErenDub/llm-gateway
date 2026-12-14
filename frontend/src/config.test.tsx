import { fireEvent, screen } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '@/test/render'
import { overrideHandlers } from '@/test/server'

const ORIGIN = window.location.origin
const CHAT_URL = `${ORIGIN}/v1/chat/completions`
const BODY = { model: 'fast-chat', messages: [] }

// The base URL is read when a module loads, so each test imports afresh.
beforeEach(() => vi.resetModules())

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

describe('an undefined VITE_API_BASE_URL', () => {
  it('uses the dev gateway', async () => {
    vi.stubEnv('VITE_API_BASE_URL', undefined)

    const { apiBaseUrl } = await import('@/config')

    expect(apiBaseUrl).toBe('http://localhost:8000')
  })
})

describe('an empty VITE_API_BASE_URL', () => {
  beforeEach(() => vi.stubEnv('VITE_API_BASE_URL', ''))

  it('makes apiFetch request the current origin', async () => {
    overrideHandlers(
      http.get(`${ORIGIN}/healthz`, () => HttpResponse.json({ status: 'ok' })),
    )
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    const { apiFetch } = await import('@/api/client')

    const { data } = await apiFetch('/healthz', { auth: 'none' })

    expect(data).toEqual({ status: 'ok' })
    expect(fetchSpy).toHaveBeenCalledWith('/healthz', expect.anything())
    fetchSpy.mockRestore()
  })

  it('makes streamChatCompletion request the current origin', async () => {
    overrideHandlers(
      http.post(CHAT_URL, () => new HttpResponse('data: [DONE]\n\n')),
    )
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    const { streamChatCompletion } = await import('@/api/stream')

    await streamChatCompletion({
      apiKey: 'sk-test',
      body: BODY,
      signal: new AbortController().signal,
    })

    expect(fetchSpy).toHaveBeenCalledWith(
      '/v1/chat/completions',
      expect.anything(),
    )
    fetchSpy.mockRestore()
  })

  it('names the origin when the gateway cannot be reached', async () => {
    overrideHandlers(http.get(`${ORIGIN}/healthz`, () => HttpResponse.error()))
    const { apiFetch } = await import('@/api/client')

    await expect(apiFetch('/healthz', { auth: 'none' })).rejects.toThrow(
      `Cannot reach the gateway at same origin (${ORIGIN}).`,
    )
  })

  it('copies a curl command with an absolute URL', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    const { CurlButton } =
      await import('@/pages/playground/_components/CurlButton')
    renderWithProviders(<CurlButton request={BODY} />)

    fireEvent.click(screen.getByRole('button', { name: 'Copy as curl' }))

    await vi.waitFor(() => expect(writeText).toHaveBeenCalled())
    expect(writeText.mock.calls[0][0]).toContain(`curl '${CHAT_URL}'`)
  })

  it('shows the effective URL in the health badge tooltip', async () => {
    // Radix measures the tooltip, and jsdom has no ResizeObserver.
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    )
    overrideHandlers(http.get(`${ORIGIN}/healthz`, () => HttpResponse.json({})))
    const { HealthBadge } = await import('@/ui/HealthBadge')
    renderWithProviders(<HealthBadge />)

    fireEvent.focus(screen.getByRole('status'))

    expect((await screen.findByRole('tooltip')).textContent).toBe(
      `same origin (${ORIGIN})`,
    )
  })
})
