import { useSearchParams } from 'react-router'

import type { RequestStatus } from '@/api/queries'
import { isUuid } from '@/lib/uuid'

export interface Filters {
  apiKeyId?: string
  model?: string
  status?: RequestStatus
}

export interface FilterParams extends Filters {
  /** 1-based. */
  page: number
}

export const NO_FILTERS: Filters = {
  apiKeyId: undefined,
  model: undefined,
  status: undefined,
}

export function hasFilters({ apiKeyId, model, status }: Filters): boolean {
  return [apiKeyId, model, status].some((item) => item !== undefined)
}

const URL_NAMES = {
  apiKeyId: 'key',
  model: 'model',
  status: 'status',
} as const satisfies Record<keyof Filters, string>

function readPage(text: string | null): number {
  const page = /^[1-9]\d*$/.test(text ?? '') ? Number(text) : 1
  return Number.isSafeInteger(page) ? page : 1
}

function readFilterParams(params: URLSearchParams): FilterParams {
  const key = params.get(URL_NAMES.apiKeyId) ?? ''
  const status = params.get(URL_NAMES.status)
  return {
    apiKeyId: isUuid(key) ? key : undefined,
    model: params.get(URL_NAMES.model) || undefined,
    status: status === 'ok' || status === 'error' ? status : undefined,
    page: readPage(params.get('page')),
  }
}

/** A filter named in `changes` as undefined is removed. */
function withFilters(
  current: URLSearchParams,
  changes: Filters,
): URLSearchParams {
  const next = new URLSearchParams(current)
  for (const field of Object.keys(changes) as (keyof Filters)[]) {
    const value = changes[field]
    if (value) next.set(URL_NAMES[field], value)
    else next.delete(URL_NAMES[field])
  }
  if (next.toString() !== current.toString()) next.delete('page')
  return next
}

function withPage(current: URLSearchParams, page: number): URLSearchParams {
  const next = new URLSearchParams(current)
  if (page > 1) next.set('page', String(page))
  else next.delete('page')
  return next
}

/**
 * The filters in `?key=&model=&status=&page=`; a missing or invalid one takes its
 * default. To change several filters, pass them in one call.
 */
export function useFilterParams() {
  const [params, setParams] = useSearchParams()

  /** Replaces the history entry and, if a filter changed, returns to page 1. */
  function setFilters(changes: Filters) {
    setParams((current) => withFilters(current, changes), { replace: true })
  }

  /** Adds a history entry unless told to replace, so Back returns. */
  function setPage(page: number, options?: { replace: boolean }) {
    setParams((current) => withPage(current, page), options)
  }

  return [readFilterParams(params), { setFilters, setPage }] as const
}
