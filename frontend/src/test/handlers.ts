import { http, HttpResponse, type HttpHandler } from 'msw'

import type { ApiKeyOut, CreatedApiKey, CreateKeyRequest } from '@/api/client'
import { apiBaseUrl } from '@/config'

export const ADMIN_TOKEN = 'test-admin-token'
export const CREATED_SECRET = 'gw_new0123456789abcdefghijklmnopqrstuvwxyz'
export const KEYS_URL = `${apiBaseUrl}/admin/keys`

const NOW = '2026-01-02T00:00:00Z'

export function apiKey(overrides: Partial<ApiKeyOut> = {}): ApiKeyOut {
  return {
    id: '00000000-0000-4000-8000-000000000001',
    name: 'billing-service',
    prefix: 'gw_abc123def',
    status: 'active',
    created_at: '2026-01-01T00:00:00Z',
    last_used_at: null,
    revoked_at: null,
    ...overrides,
  }
}

/** What the fake gateway holds and has been asked to do. */
export const gateway = {
  keys: [] as ApiKeyOut[],
  listRequests: 0,
  revokedIds: [] as string[],
  reset(): void {
    this.keys = []
    this.listRequests = 0
    this.revokedIds = []
  },
}

export function errorResponse(
  status: number,
  message: string,
  param: string | null = null,
) {
  const error = { message, type: 'invalid_request_error', param, code: null }
  return HttpResponse.json({ error }, { status })
}

function authorized(request: Request): boolean {
  return request.headers.get('Authorization') === `Bearer ${ADMIN_TOKEN}`
}

const unauthorized = () => errorResponse(401, 'Invalid admin token.')

const listKeys = http.get(KEYS_URL, ({ request }) => {
  if (!authorized(request)) return unauthorized()
  gateway.listRequests += 1
  return HttpResponse.json({ data: gateway.keys })
})

const createKey = http.post(KEYS_URL, async ({ request }) => {
  if (!authorized(request)) return unauthorized()
  const { name } = (await request.json()) as CreateKeyRequest
  const key = apiKey({
    id: '00000000-0000-4000-8000-000000000099',
    name,
    prefix: CREATED_SECRET.slice(0, 12),
    created_at: NOW,
  })
  gateway.keys = [key, ...gateway.keys]
  const created: CreatedApiKey = { ...key, key: CREATED_SECRET }
  return HttpResponse.json(created, { status: 201 })
})

const revokeKey = http.delete(`${KEYS_URL}/:id`, ({ request, params }) => {
  if (!authorized(request)) return unauthorized()
  const key = gateway.keys.find((item) => item.id === params.id)
  if (!key) return errorResponse(404, 'API key not found.')
  gateway.revokedIds.push(key.id)
  const revoked: ApiKeyOut = { ...key, status: 'revoked', revoked_at: NOW }
  gateway.keys = gateway.keys.map((item) => (item === key ? revoked : item))
  return HttpResponse.json(revoked)
})

export const handlers: HttpHandler[] = [listKeys, createKey, revokeKey]
