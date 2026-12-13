import type { RequestDetail } from '@/api/client'

/** `record` is undefined while loading and null if there is none. */
export type UsageRecord = RequestDetail | null | undefined
