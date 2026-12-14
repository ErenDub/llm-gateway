import {
  focusManager,
  QueryClient,
  QueryClientProvider,
} from '@tanstack/react-query'
import { act, renderHook, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { setAdminToken } from '@/auth/adminToken'
import { apiBaseUrl } from '@/config'
import { ADMIN_TOKEN, errorResponse } from '@/test/handlers'
import { overrideHandlers } from '@/test/server'

import {
  useCatalog,
  useChatCompletion,
  useProviderStats,
  useRequestDetail,
  useRequests,
  useUsage,
} from './queries'

const CHAT_URL = `${apiBaseUrl}/v1/chat/completions`
const DETAIL_URL = `${apiBaseUrl}/admin/requests/:id`
const ADMIN_BEARER = `Bearer ${ADMIN_TOKEN}`
const REQUEST = {
  model: 'fast',
  messages: [{ role: 'user' as const, content: 'hi' }],
}

function wrapper() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  )
}

function render<T>(hook: () => T) {
  return renderHook(hook, { wrapper: wrapper() })
}

beforeEach(() => setAdminToken(ADMIN_TOKEN))

describe('useCatalog', () => {
  it('reads the catalog with the admin token', async () => {
    let authorization: string | null = null
    overrideHandlers(
      http.get(`${apiBaseUrl}/admin/catalog`, ({ request }) => {
        authorization = request.headers.get('Authorization')
        return HttpResponse.json({ data: [] })
      }),
    )

    const { result } = render(() => useCatalog())

    await waitFor(() => expect(result.current.data).toEqual({ data: [] }))
    expect(authorization).toBe(ADMIN_BEARER)
  })
})

describe('useChatCompletion', () => {
  it('sends the key and returns the body, headers and latency', async () => {
    let authorization: string | null = null
    let sent: unknown
    overrideHandlers(
      http.post(CHAT_URL, async ({ request }) => {
        authorization = request.headers.get('Authorization')
        sent = await request.json()
        return HttpResponse.json(
          { id: 'chatcmpl-1' },
          {
            headers: {
              'X-Gateway-Deployment': 'primary',
              'X-Gateway-Attempts': '2',
              'X-Request-Id': 'req-1',
            },
          },
        )
      }),
    )
    const { result } = render(() => useChatCompletion('gw_playground'))

    const completion = await act(() => result.current.mutateAsync(REQUEST))

    expect(authorization).toBe('Bearer gw_playground')
    expect(sent).toEqual(REQUEST)
    expect(completion.body).toEqual({ id: 'chatcmpl-1' })
    expect(completion.headers).toEqual({
      deployment: 'primary',
      attempts: 2,
      requestId: 'req-1',
    })
    expect(completion.clientLatencyMs).toBeGreaterThanOrEqual(0)
  })

  it('reports absent headers as null', async () => {
    overrideHandlers(http.post(CHAT_URL, () => HttpResponse.json({})))
    const { result } = render(() => useChatCompletion('gw_playground'))

    const completion = await act(() => result.current.mutateAsync(REQUEST))

    expect(completion.headers).toEqual({
      deployment: null,
      attempts: null,
      requestId: null,
    })
  })
})

describe('useRequestDetail', () => {
  function countedDetail(...statuses: number[]) {
    const calls = { times: [] as number[] }
    overrideHandlers(
      http.get(DETAIL_URL, ({ request, params }) => {
        if (request.headers.get('Authorization') !== ADMIN_BEARER) {
          return errorResponse(401, 'Invalid admin token.')
        }
        const status = statuses[calls.times.length] ?? 200
        calls.times.push(performance.now())
        if (status !== 200) return errorResponse(status, 'Nope.')
        return HttpResponse.json({ id: params.id })
      }),
    )
    return calls
  }

  it('does nothing without a request id', () => {
    const { result } = render(() => useRequestDetail(null))

    expect(result.current.fetchStatus).toBe('idle')
  })

  it('polls a 404 every 300 ms until the record exists', async () => {
    const calls = countedDetail(404, 404, 404)
    const { result } = render(() => useRequestDetail('req-1'))

    await waitFor(() => expect(result.current.data).toEqual({ id: 'req-1' }), {
      timeout: 3000,
    })
    expect(calls.times).toHaveLength(4)
    // Timers can fire a millisecond or so early.
    expect(calls.times[1] - calls.times[0]).toBeGreaterThanOrEqual(290)
  })

  it('gives up after about 2 s with null, not an error', async () => {
    const calls = countedDetail(...Array<number>(20).fill(404))
    const { result } = render(() => useRequestDetail('req-1'))

    await waitFor(() => expect(result.current.data).toBeNull(), {
      timeout: 3000,
    })
    expect(result.current.isError).toBe(false)
    expect(calls.times).toHaveLength(7)
  })

  it('surfaces other errors without polling', async () => {
    const calls = countedDetail(500)
    const { result } = render(() => useRequestDetail('req-1'))

    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(calls.times).toHaveLength(1)
  })
})

describe('useUsage', () => {
  const RANGE = { from: '2026-12-07', to: '2026-12-13', tz: 'Asia/Tbilisi' }

  afterEach(() => {
    focusManager.setFocused(undefined)
    vi.useRealTimers()
  })

  /** Echoes `from` back, and records each query string. */
  function recordedUsage() {
    const queries: Record<string, string>[] = []
    overrideHandlers(
      http.get(`${apiBaseUrl}/admin/usage`, ({ request }) => {
        if (request.headers.get('Authorization') !== ADMIN_BEARER) {
          return errorResponse(401, 'Invalid admin token.')
        }
        const query = Object.fromEntries(new URL(request.url).searchParams)
        queries.push(query)
        return HttpResponse.json({ from: query.from })
      }),
    )
    return queries
  }

  it('sends the range and zone, grouped by day', async () => {
    const queries = recordedUsage()

    const { result } = render(() => useUsage(RANGE))

    await waitFor(() =>
      expect(result.current.data).toEqual({ from: RANGE.from }),
    )
    expect(queries).toEqual([{ ...RANGE, group_by: 'day' }])
  })

  it('sends another grouping', async () => {
    const queries = recordedUsage()

    const { result } = render(() => useUsage({ ...RANGE, groupBy: 'model' }))

    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(queries[0].group_by).toBe('model')
  })

  it('keeps the previous data while a new range loads', async () => {
    recordedUsage()
    const { result, rerender } = renderHook(
      (from: string) => useUsage({ ...RANGE, from }),
      { wrapper: wrapper(), initialProps: RANGE.from },
    )
    await waitFor(() => expect(result.current.isSuccess).toBe(true))

    rerender('2026-11-14')

    expect(result.current.data).toEqual({ from: RANGE.from })
    expect(result.current.isPlaceholderData).toBe(true)
    await waitFor(() =>
      expect(result.current.data).toEqual({ from: '2026-11-14' }),
    )
  })

  it('refetches every 30 s only while the tab is visible', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const queries = recordedUsage()
    const { result } = render(() => useUsage(RANGE))
    await waitFor(() => expect(result.current.isSuccess).toBe(true))

    await act(() => vi.advanceTimersByTimeAsync(30_000))
    await waitFor(() => expect(queries).toHaveLength(2))

    act(() => focusManager.setFocused(false))
    await act(() => vi.advanceTimersByTimeAsync(90_000))
    expect(queries).toHaveLength(2)
  })
})

/** Echoes the query string back as `query`, and records each one. */
function recorded(path: string) {
  const queries: Record<string, string>[] = []
  overrideHandlers(
    http.get(`${apiBaseUrl}${path}`, ({ request }) => {
      if (request.headers.get('Authorization') !== ADMIN_BEARER) {
        return errorResponse(401, 'Invalid admin token.')
      }
      const query = Object.fromEntries(new URL(request.url).searchParams)
      queries.push(query)
      return HttpResponse.json({ query })
    }),
  )
  return queries
}

const LIST_RANGE = { from: '2026-12-07', to: '2026-12-13', tz: 'Asia/Tbilisi' }
const PAGE = { ...LIST_RANGE, limit: 25, offset: 0 }
const PAGE_QUERY = { ...LIST_RANGE, limit: '25', offset: '0' }

describe('useRequests', () => {
  it('leaves absent filters out of the query', async () => {
    const queries = recorded('/admin/requests')

    const { result } = render(() => useRequests(PAGE))

    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(queries).toEqual([PAGE_QUERY])
  })

  it('sends every filter under its API name', async () => {
    const queries = recorded('/admin/requests')

    const { result } = render(() =>
      useRequests({
        ...PAGE,
        offset: 50,
        apiKeyId: 'key-1',
        model: 'fast-chat',
        status: 'error',
      }),
    )

    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(queries).toEqual([
      {
        ...PAGE_QUERY,
        offset: '50',
        api_key_id: 'key-1',
        model: 'fast-chat',
        status: 'error',
      },
    ])
  })
})

describe('useProviderStats', () => {
  it.each([true, false])('sends include_injected=%s', async (include) => {
    const queries = recorded('/admin/usage/providers')

    const { result } = render(() =>
      useProviderStats({ ...LIST_RANGE, includeInjected: include }),
    )

    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(queries).toEqual([
      { ...LIST_RANGE, include_injected: String(include) },
    ])
  })
})

/** The parts of a query result that both list hooks share. */
type LiveHook = (from: string) => {
  data: unknown
  isSuccess: boolean
  isPlaceholderData: boolean
}

describe.each<{ name: string; path: string; useHook: LiveHook }>([
  {
    name: 'useRequests',
    path: '/admin/requests',
    useHook: (from: string) => useRequests({ ...PAGE, from }),
  },
  {
    name: 'useProviderStats',
    path: '/admin/usage/providers',
    useHook: (from: string) =>
      useProviderStats({ ...LIST_RANGE, from, includeInjected: true }),
  },
])('$name refreshing', ({ path, useHook }) => {
  afterEach(() => {
    focusManager.setFocused(undefined)
    vi.useRealTimers()
  })

  function renderFrom() {
    return renderHook(useHook, {
      wrapper: wrapper(),
      initialProps: LIST_RANGE.from,
    })
  }

  it('keeps the previous data while a new range loads', async () => {
    recorded(path)
    const { result, rerender } = renderFrom()
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    const previous = result.current.data

    rerender('2026-11-14')

    expect(result.current.data).toEqual(previous)
    expect(result.current.isPlaceholderData).toBe(true)
    await waitFor(() => expect(result.current.isPlaceholderData).toBe(false))
  })

  it('refetches every 30 s only while the tab is visible', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const queries = recorded(path)
    const { result } = renderFrom()
    await waitFor(() => expect(result.current.isSuccess).toBe(true))

    await act(() => vi.advanceTimersByTimeAsync(30_000))
    await waitFor(() => expect(queries).toHaveLength(2))

    act(() => focusManager.setFocused(false))
    await act(() => vi.advanceTimersByTimeAsync(90_000))
    expect(queries).toHaveLength(2)
  })
})
