import type { ApiKeyOut } from '@/api/client'

export type KeyFilter = 'all' | ApiKeyOut['status']

export function filterKeys(keys: ApiKeyOut[], filter: KeyFilter): ApiKeyOut[] {
  return filter === 'all' ? keys : keys.filter((key) => key.status === filter)
}
