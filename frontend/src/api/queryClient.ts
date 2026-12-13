import { MutationCache, QueryCache, QueryClient } from '@tanstack/react-query'

import { rejectAdminToken } from '@/auth/adminToken'

import { ApiError } from './client'

const MAX_RETRIES = 1
const STALE_TIME_MS = 10_000

function handleError(error: unknown): void {
  if (!(error instanceof ApiError) || !error.adminTokenRejected) return
  rejectAdminToken()
  // Drop cached admin data so it can't show up in the next session.
  queryClient.clear()
}

// A 4xx answer will not change on retry, and retrying would delay the handler above.
function shouldRetry(failureCount: number, error: Error): boolean {
  const clientError =
    error instanceof ApiError && error.status >= 400 && error.status < 500
  return !clientError && failureCount < MAX_RETRIES
}

export const queryClient = new QueryClient({
  queryCache: new QueryCache({ onError: handleError }),
  mutationCache: new MutationCache({ onError: handleError }),
  defaultOptions: {
    queries: {
      retry: shouldRetry,
      refetchOnWindowFocus: false,
      staleTime: STALE_TIME_MS,
    },
  },
})
