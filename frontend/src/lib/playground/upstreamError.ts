import type { ApiError } from '@/api/client'

const UPSTREAM_ACCOUNT_CODES = new Set([
  'upstream_auth_error',
  'upstream_insufficient_credits',
])

export function isUpstreamAccountError({ status, code }: ApiError): boolean {
  return status === 502 && UPSTREAM_ACCOUNT_CODES.has(code ?? '')
}
