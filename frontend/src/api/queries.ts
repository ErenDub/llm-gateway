import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  apiFetch,
  type ApiKeyList,
  type ApiKeyOut,
  type CreatedApiKey,
  type CreateKeyRequest,
} from './client'

export const queryKeys = {
  keys: ['admin', 'keys'],
  catalog: ['admin', 'catalog'],
  usage: ['admin', 'usage'],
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
