import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'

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
  type ProviderStats,
  type RequestDetail,
  type RequestList,
  type UsageResponse,
} from './client'
import type { operations } from './schema'

const DETAIL_POLL_MS = 300
/** The first lookup and six more: about 2 s in all. */
const DETAIL_LOOKUPS = 7
const USAGE_REFETCH_MS = 30_000

/** Keeps the last result on screen while loading; a hidden tab does not poll. */
const LIVE_QUERY = {
  placeholderData: keepPreviousData,
  refetchInterval: USAGE_REFETCH_MS,
  refetchIntervalInBackground: false,
} as const

export const queryKeys = {
  keys: ['admin', 'keys'],
  catalog: ['admin', 'catalog'],
  usage: ['admin', 'usage'],
  providers: ['admin', 'usage', 'providers'],
  requestList: ['admin', 'requests', 'list'],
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

type UsageQuery = NonNullable<
  operations['get_usage_admin_usage_get']['parameters']['query']
>

export interface UsageParams {
  /** Inclusive local dates in `tz`, as "YYYY-MM-DD". */
  from: NonNullable<UsageQuery['from']>
  to: NonNullable<UsageQuery['to']>
  tz: NonNullable<UsageQuery['tz']>
  groupBy?: UsageQuery['group_by']
}

export function useUsage({ from, to, tz, groupBy = 'day' }: UsageParams) {
  const params = { from, to, tz, group_by: groupBy }
  return useQuery({
    queryKey: [...queryKeys.usage, params],
    queryFn: async ({ signal }) => {
      const path = `/admin/usage?${new URLSearchParams(params)}`
      return (await apiFetch<UsageResponse>(path, { auth: 'admin', signal }))
        .data
    },
    ...LIVE_QUERY,
  })
}

/** The query string of the parameters that have a value. */
function queryString(
  params: Record<string, string | number | boolean | null | undefined>,
): string {
  const search = new URLSearchParams()
  for (const [name, value] of Object.entries(params)) {
    if (value !== undefined && value !== null) search.set(name, String(value))
  }
  return search.toString()
}

async function getAdmin<T>(path: string, signal: AbortSignal): Promise<T> {
  return (await apiFetch<T>(path, { auth: 'admin', signal })).data
}

type RequestsQuery = NonNullable<
  operations['get_requests_admin_requests_get']['parameters']['query']
>

export type RequestStatus = NonNullable<RequestsQuery['status']>

export interface RequestsParams extends Pick<
  UsageParams,
  'from' | 'to' | 'tz'
> {
  apiKeyId?: NonNullable<RequestsQuery['api_key_id']>
  model?: NonNullable<RequestsQuery['model']>
  status?: RequestStatus
  limit: NonNullable<RequestsQuery['limit']>
  offset: NonNullable<RequestsQuery['offset']>
}

export function useRequests(options: RequestsParams) {
  const { from, to, tz, apiKeyId, model, status, limit, offset } = options
  const params = {
    from,
    to,
    tz,
    api_key_id: apiKeyId,
    model,
    status,
    limit,
    offset,
  } satisfies RequestsQuery
  return useQuery({
    queryKey: [...queryKeys.requestList, params],
    queryFn: ({ signal }) =>
      getAdmin<RequestList>(`/admin/requests?${queryString(params)}`, signal),
    ...LIVE_QUERY,
  })
}

type ProviderStatsQuery = NonNullable<
  operations['get_usage_providers_admin_usage_providers_get']['parameters']['query']
>

export interface ProviderStatsParams extends Pick<
  UsageParams,
  'from' | 'to' | 'tz'
> {
  includeInjected: NonNullable<ProviderStatsQuery['include_injected']>
}

export function useProviderStats(options: ProviderStatsParams) {
  const { from, to, tz, includeInjected } = options
  const params = {
    from,
    to,
    tz,
    include_injected: includeInjected,
  } satisfies ProviderStatsQuery
  return useQuery({
    queryKey: [...queryKeys.providers, params],
    queryFn: ({ signal }) => {
      const path = `/admin/usage/providers?${queryString(params)}`
      return getAdmin<ProviderStats>(path, signal)
    },
    ...LIVE_QUERY,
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

export function gatewayHeaders(headers: Headers): ChatCompletionMeta['headers'] {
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
 * The gateway may record a request just after its response ends, so a missing
 * record is polled for. Null if it never appears.
 */
async function pollRequest(
  id: string,
  signal: AbortSignal,
): Promise<RequestDetail | null> {
  for (let lookup = 1; ; lookup++) {
    const found = await findRequest(id, signal)
    if (found || lookup === DETAIL_LOOKUPS) return found
    await new Promise((resolve) => setTimeout(resolve, DETAIL_POLL_MS))
    signal.throwIfAborted()
  }
}

/** `data` is null if there is no record. Pass null until the request is over. */
export function useRequestDetail(requestId: string | null) {
  return useQuery({
    queryKey: queryKeys.request(requestId),
    // `enabled` keeps this from running without an id.
    queryFn: ({ signal }) => pollRequest(requestId as string, signal),
    enabled: requestId !== null,
  })
}
