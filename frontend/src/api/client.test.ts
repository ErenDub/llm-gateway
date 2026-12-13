import { afterEach, describe, expect, it, vi } from 'vitest'

import { apiBaseUrl } from '@/config'

import { ApiError, apiFetch } from './client'

async function failure(): Promise<unknown> {
  return apiFetch('/v1/models', { auth: 'none' }).catch(
    (error: unknown) => error,
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('apiFetch', () => {
  it('parses an OpenAI error body into an ApiError', async () => {
    const body = {
      error: {
        message: 'The model does not exist.',
        type: 'invalid_request_error',
        param: 'model',
        code: 'model_not_found',
      },
    }
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify(body), {
          status: 404,
          headers: { 'X-Request-Id': 'req-123' },
        }),
      ),
    )

    const error = await failure()

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({
      status: 404,
      message: 'The model does not exist.',
      type: 'invalid_request_error',
      code: 'model_not_found',
      param: 'model',
      requestId: 'req-123',
    })
  })

  it('turns a fetch TypeError into a status 0 ApiError', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockRejectedValue(new TypeError('Failed to fetch')),
    )

    const error = await failure()

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({
      status: 0,
      message: `Cannot reach the gateway at ${apiBaseUrl}. Is the backend running?`,
    })
  })
})
