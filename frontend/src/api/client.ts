import { getAdminToken } from '@/auth/adminToken'
import { apiBaseUrl, apiBaseUrlLabel } from '@/config'

import type { components } from './schema'

export type Schema<Name extends keyof components['schemas']> =
  components['schemas'][Name]

export type ApiKeyOut = Schema<'ApiKeyOut'>
export type ApiKeyList = Schema<'ApiKeyList'>
export type CreateKeyRequest = Schema<'CreateKeyRequest'>
export type CreatedApiKey = Schema<'CreatedApiKey'>
export type CatalogOut = Schema<'CatalogOut'>
export type FaultIn = Schema<'FaultIn'>
export type FaultList = Schema<'FaultList'>
export type ModelList = Schema<'ModelList'>
export type UsageResponse = Schema<'UsageResponse'>
export type ProviderStats = Schema<'ProviderStats'>
export type RequestList = Schema<'RequestList'>
export type RequestDetail = Schema<'RequestDetail'>
export type ChatCompletionRequest = Schema<'ChatCompletionRequest'>

/**
 * The parts of a non-streaming completion the console reads. Written by hand:
 * the gateway relays the upstream body, so schema.d.ts types it as `unknown`.
 */
export interface ChatCompletion {
  id: string
  model: string
  choices: {
    index: number
    message: { role: string; content: string | null }
    finish_reason: string | null
  }[]
  usage?: {
    prompt_tokens: number
    completion_tokens: number
    total_tokens: number
  }
}

interface ApiErrorBody {
  message: string
  type: string
  param: string | null
  code: string | null
}

interface ApiErrorDetails {
  status: number
  type?: string
  code?: string | null
  param?: string | null
  requestId?: string | null
  headers?: Headers
  adminTokenRejected?: boolean
}

export class ApiError extends Error {
  status: number
  type?: string
  code?: string | null
  param?: string | null
  requestId?: string | null
  /** Absent when there was no response. */
  headers?: Headers
  /** The saved admin token was sent and got a 401. */
  adminTokenRejected: boolean

  constructor(message: string, details: ApiErrorDetails) {
    super(message)
    this.name = 'ApiError'
    this.status = details.status
    this.type = details.type
    this.code = details.code
    this.param = details.param
    this.requestId = details.requestId
    this.headers = details.headers
    this.adminTokenRejected = details.adminTokenRejected ?? false
  }
}

export interface ApiFetchOptions {
  auth: 'admin' | 'key' | 'none'
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  signal?: AbortSignal
  /** Sent as the Bearer token when `auth` is "key". */
  apiKey?: string
  /** Overrides the saved token when `auth` is "admin", e.g. to validate a new one. */
  adminToken?: string
}

export interface ApiResult<T> {
  data: T
  headers: Headers
}

function bearerToken(options: ApiFetchOptions): string | null | undefined {
  if (options.auth === 'admin') return options.adminToken ?? getAdminToken()
  return options.auth === 'key' ? options.apiKey : undefined
}

export function buildRequest(
  options: ApiFetchOptions,
  token: string | null | undefined,
): RequestInit {
  const headers = new Headers()
  if (token) headers.set('Authorization', `Bearer ${token}`)

  const hasBody = options.body !== undefined
  if (hasBody) headers.set('Content-Type', 'application/json')

  return {
    method: options.method ?? 'GET',
    headers,
    body: hasBody ? JSON.stringify(options.body) : undefined,
    signal: options.signal,
  }
}

// fetch and body reads reject with TypeError when the network or CORS fails.
// Aborts are a different error and pass through unchanged.
export function toNetworkError(error: unknown): unknown {
  if (!(error instanceof TypeError)) return error
  return new ApiError(
    `Cannot reach the gateway at ${apiBaseUrlLabel}. Is the backend running?`,
    { status: 0 },
  )
}

async function send(
  url: string,
  init: RequestInit,
): Promise<{ response: Response; text: string }> {
  try {
    const response = await fetch(url, init)
    return { response, text: await response.text() }
  } catch (error) {
    throw toNetworkError(error)
  }
}

function parseJson(text: string): unknown {
  try {
    return JSON.parse(text)
  } catch {
    return undefined
  }
}

export function toApiError(
  response: Response,
  text: string,
  adminTokenRejected: boolean,
): ApiError {
  // Anything not in the OpenAI error shape (e.g. a proxy's HTML page) has no `error`.
  const body = parseJson(text) as
    | { error?: Partial<ApiErrorBody> }
    | null
    | undefined
  const error = body?.error
  return new ApiError(
    error?.message ?? `Request failed with HTTP ${response.status}`,
    {
      status: response.status,
      type: error?.type,
      code: error?.code,
      param: error?.param,
      requestId: response.headers.get('X-Request-Id'),
      headers: response.headers,
      adminTokenRejected,
    },
  )
}

function parseData(response: Response, text: string): unknown {
  if (response.status === 204) return undefined
  const data = parseJson(text)
  if (data !== undefined) return data
  throw new ApiError('The gateway returned a response that is not valid JSON.', {
    status: response.status,
    requestId: response.headers.get('X-Request-Id'),
    headers: response.headers,
  })
}

export async function apiFetch<T>(
  path: string,
  options: ApiFetchOptions,
): Promise<ApiResult<T>> {
  const token = bearerToken(options)
  const { response, text } = await send(
    `${apiBaseUrl}${path}`,
    buildRequest(options, token),
  )
  if (!response.ok) {
    // Compared after the response, so a late 401 for an old token is ignored.
    const rejected =
      options.auth === 'admin' &&
      response.status === 401 &&
      token === getAdminToken()
    throw toApiError(response, text, rejected)
  }
  return { data: parseData(response, text) as T, headers: response.headers }
}
