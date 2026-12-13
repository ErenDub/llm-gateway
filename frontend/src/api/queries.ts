import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  ApiError,
  apiFetch,
  type ApiKeyList,
  type ApiKeyOut,
  type CatalogOut,
  type ChatCompletion,
  type ChatCompletionRequest,
  type CreatedApiKey,
  type CreateKeyRequest,
  type RequestDetail,
} from './client'

const DETAIL_RETRY_DELAY_MS = 500

export const queryKeys = {
  keys: ['admin', 'keys'],
  catalog: ['admin', 'catalog'],
  usage: ['admin', 'usage'],
  request: (id: string | null) => ['admin', 'requests', id] as const,
} as const

export function useApiKeys() {
  return useQuery({
    queryKey: queryKeys.keys,
    queryFn: async ({ signal }) =>
      (await apiFetch<ApiKeyList>('/admin/keys', { auth: 'admin', signal }))
        .data,
  })
}

/**
 * The result carries the plain secret, which the API returns only once. It never
 * enters the query cache; the mutation holds it until `reset()` or unmount.
 */
export function useCreateApiKey() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (body: CreateKeyRequest) =>
      (
        await apiFetch<CreatedApiKey>('/admin/keys', {
          auth: 'admin',
          method: 'POST',
          body,
        })
      ).data,
    // Not awaited: the caller shouldn't wait on the list to see the secret.
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.keys })
    },
    // Drop the secret from the mutation cache as soon as nothing observes it.
    gcTime: 0,
  })
}

export function useRevokeApiKey() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (id: ApiKeyOut['id']) =>
      (
        await apiFetch<ApiKeyOut>(`/admin/keys/${encodeURIComponent(id)}`, {
          auth: 'admin',
          method: 'DELETE',
        })
      ).data,
    // Awaited: stay pending until the list shows the key as revoked.
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.keys }),
  })
}

export function useCatalog() {
  return useQuery({
    queryKey: queryKeys.catalog,
    queryFn: async ({ signal }) =>
      (await apiFetch<CatalogOut>('/admin/catalog', { auth: 'admin', signal }))
        .data,
  })
}

/** This hook reads the reply as one JSON document, so it cannot stream. */
export type ChatCompletionInput = Omit<
  ChatCompletionRequest,
  'stream' | 'stream_options'
> & { stream?: false }

/** What is known about a finished request, whether or not it succeeded. */
export interface ChatCompletionMeta {
  headers: {
    deployment: string | null
    attempts: number | null
    requestId: string | null
  }
  /** Measured in the browser, from sending the request to reading the body. */
  clientLatencyMs: number
}

export interface ChatCompletionResult extends ChatCompletionMeta {
  body: ChatCompletion
}

/** An ApiError that keeps what the failed response said about itself. */
export class ChatError extends ApiError {
  meta: ChatCompletionMeta

  constructor(error: ApiError, clientLatencyMs: number) {
    super(error.message, error)
    this.name = 'ChatError'
    const headers = gatewayHeaders(error.headers ?? new Headers())
    this.meta = { headers, clientLatencyMs }
  }
}

function gatewayHeaders(headers: Headers): ChatCompletionMeta['headers'] {
  const attempts = headers.get('X-Gateway-Attempts')
  return {
    deployment: headers.get('X-Gateway-Deployment'),
    attempts: attempts === null ? null : Number(attempts),
    requestId: headers.get('X-Request-Id'),
  }
}

async function postChatCompletion(
  apiKey: string | null,
  body: ChatCompletionInput,
): Promise<ChatCompletionResult> {
  const startedAt = performance.now()
  try {
    const { data, headers } = await apiFetch<ChatCompletion>(
      '/v1/chat/completions',
      { auth: 'key', apiKey: apiKey ?? undefined, method: 'POST', body },
    )
    return {
      body: data,
      headers: gatewayHeaders(headers),
      clientLatencyMs: performance.now() - startedAt,
    }
  } catch (error) {
    if (!(error instanceof ApiError)) throw error
    throw new ChatError(error, performance.now() - startedAt)
  }
}

/** The key is a hook argument so it never enters the mutation cache. */
export function useChatCompletion(apiKey: string | null) {
  return useMutation({
    mutationFn: (body: ChatCompletionInput) => postChatCompletion(apiKey, body),
  })
}

async function findRequest(
  id: string,
  signal: AbortSignal,
): Promise<RequestDetail | null> {
  try {
    const path = `/admin/requests/${encodeURIComponent(id)}`
    return (await apiFetch<RequestDetail>(path, { auth: 'admin', signal })).data
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

/**
 * The gateway may not have recorded a request that has only just finished, so a
 * missing one is looked up once more. `data` is null if it is still not there.
 */
export function useRequestDetail(requestId: string | null) {
  return useQuery({
    queryKey: queryKeys.request(requestId),
    queryFn: async ({ signal }) => {
      // `enabled` keeps this from running without an id.
      const id = requestId as string
      const found = await findRequest(id, signal)
      if (found) return found
      await new Promise((resolve) => setTimeout(resolve, DETAIL_RETRY_DELAY_MS))
      return findRequest(id, signal)
    },
    enabled: requestId !== null,
  })
}
