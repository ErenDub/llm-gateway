import { http, HttpResponse, type HttpHandler } from 'msw'

import type {
  ApiKeyOut,
  CatalogOut,
  ChatCompletion,
  ChatCompletionRequest,
  CreatedApiKey,
  CreateKeyRequest,
  RequestDetail,
  RequestList,
  Schema,
} from '@/api/client'
import { apiBaseUrl } from '@/config'

export const ADMIN_TOKEN = 'test-admin-token'
export const CREATED_SECRET = 'gw_new0123456789abcdefghijklmnopqrstuvwxyz'
export const KEYS_URL = `${apiBaseUrl}/admin/keys`
export const PLAYGROUND_KEY = 'gw_aB3x0123456789abcdefghijklmnopqrst6UI'
export const CHAT_URL = `${apiBaseUrl}/v1/chat/completions`
export const CATALOG_URL = `${apiBaseUrl}/admin/catalog`
export const REQUEST_URL = `${apiBaseUrl}/admin/requests/:id`
export const REQUESTS_URL = `${apiBaseUrl}/admin/requests`
export const PROVIDERS_URL = `${apiBaseUrl}/admin/usage/providers`
export const REQUEST_ID = '00000000-0000-4000-8000-0000000000aa'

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
  chatRequests: [] as {
    authorization: string | null
    body: ChatCompletionRequest
  }[],
  reset(): void {
    this.chatRequests = []
    this.keys = []
    this.listRequests = 0
    this.revokedIds = []
  },
}

export function errorResponse(
  status: number,
  message: string,
  param: string | null = null,
  code: string | null = null,
) {
  const error = { message, type: 'invalid_request_error', param, code }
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

function alias(
  name: string,
  description: string,
  models: [string, string][],
): CatalogOut['data'][number] {
  return {
    name,
    description,
    deployments: models.map(([deployment, modelId]) => ({
      name: `${name}.${deployment}`,
      provider: 'kodikrouter',
      model_id: modelId,
      input_price_per_1m: '0.08',
      output_price_per_1m: '0.45',
    })),
  }
}

// Part of backend/catalog.yaml, with fast-chat deliberately not first.
export const CATALOG: CatalogOut = {
  data: [
    alias('smart-chat', 'High-quality chat with cross-vendor fallback', [
      ['claude-opus', 'anthropic/claude-opus-5.5'],
      ['gpt', 'openai/gpt-5.2'],
    ]),
    alias('fast-chat', 'Cheap and fast chat for everyday use', [
      ['gemma', 'google/gemma-3-27b-it'],
      ['qwen-flash', 'qwen/qwen3.5-flash-02-23'],
      ['nemotron', 'nvidia/nemotron-3.5-lightning'],
    ]),
  ],
}

interface ChatReply {
  content?: string | null
  finishReason?: string
  /** Attempts made; the last one served the reply. */
  attempts?: number
}

// The deployments of fast-chat, in fallback order.
const CHAIN = CATALOG.data[1].deployments

export function chatReply(reply: ChatReply = {}) {
  const { content = 'Hello there.', finishReason = 'stop' } = reply
  const attempts = reply.attempts ?? 1
  const body: ChatCompletion & { object: string; created: number } = {
    id: 'chatcmpl-1',
    object: 'chat.completion',
    created: 1767225600,
    model: 'fast-chat',
    choices: [
      {
        index: 0,
        message: { role: 'assistant', content },
        finish_reason: finishReason,
      },
    ],
    usage: { prompt_tokens: 1234, completion_tokens: 56, total_tokens: 1290 },
  }
  return HttpResponse.json(body, {
    headers: {
      'X-Gateway-Deployment': CHAIN[attempts - 1].name,
      'X-Gateway-Attempts': String(attempts),
      'X-Request-Id': REQUEST_ID,
    },
  })
}

/** The usage record of a `chatReply` with the same number of attempts. */
export function requestDetail(attempts = 1): RequestDetail {
  const tried = CHAIN.slice(0, attempts).map((deployment, index) => {
    const failed = index < attempts - 1
    return {
      attempt_no: index + 1,
      deployment: deployment.name,
      provider: deployment.provider,
      model_id: deployment.model_id,
      status_code: failed ? 503 : null,
      error: failed ? 'http: injected: status 503' : null,
      latency_ms: 120,
      created_at: NOW,
    }
  })
  return {
    id: REQUEST_ID,
    created_at: NOW,
    api_key: {
      id: '00000000-0000-4000-8000-000000000001',
      name: 'playground',
      prefix: PLAYGROUND_KEY.slice(0, 12),
    },
    alias: 'fast-chat',
    final_deployment: CHAIN[attempts - 1].name,
    provider: 'kodikrouter',
    stream: false,
    status_code: 200,
    error_type: null,
    error_message: null,
    input_tokens: 1234,
    output_tokens: 56,
    cost: '0.00001568',
    latency_ms: 842,
    ttft_ms: null,
    cancelled: false,
    usage_estimated: false,
    attempts_count: attempts,
    attempts: tried,
  }
}

/** One row of the request log. */
export function requestItem(
  overrides: Partial<Schema<'RequestItem'>> = {},
): Schema<'RequestItem'> {
  const item: Schema<'RequestItem'> & { attempts?: unknown } = requestDetail()
  delete item.attempts
  return { ...item, ...overrides }
}

const listRequestLog = http.get(REQUESTS_URL, ({ request }) => {
  if (!authorized(request)) return unauthorized()
  const empty: RequestList = { data: [], total: 0, limit: 25, offset: 0 }
  return HttpResponse.json(empty)
})

const getProviderStats = http.get(PROVIDERS_URL, ({ request }) => {
  if (!authorized(request)) return unauthorized()
  return HttpResponse.json({ by_vendor: [], by_deployment: [] })
})

const getCatalog = http.get(CATALOG_URL, ({ request }) => {
  if (!authorized(request)) return unauthorized()
  return HttpResponse.json(CATALOG)
})

const createCompletion = http.post(CHAT_URL, async ({ request }) => {
  const authorization = request.headers.get('Authorization')
  const body = (await request.json()) as ChatCompletionRequest
  gateway.chatRequests.push({ authorization, body })
  if (authorization !== `Bearer ${PLAYGROUND_KEY}`) {
    const message = 'Invalid API key provided.'
    return errorResponse(401, message, null, 'invalid_api_key')
  }
  return chatReply()
})

const getRequest = http.get(REQUEST_URL, ({ request, params }) => {
  if (!authorized(request)) return unauthorized()
  if (params.id !== REQUEST_ID) return errorResponse(404, 'Request not found.')
  return HttpResponse.json(requestDetail())
})

export const handlers: HttpHandler[] = [
  listKeys,
  createKey,
  revokeKey,
  getCatalog,
  createCompletion,
  getRequest,
  listRequestLog,
  getProviderStats,
]
