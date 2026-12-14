import { act, renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import {
  MemoryRouter,
  useLocation,
  useNavigate,
  useNavigationType,
} from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useFilterParams } from './_hooks/useFilterParams'
import { useRangeParams } from './_hooks/useRangeParams'

const KEY_ID = '00000000-0000-4000-8000-000000000001'
const FILTERED = `key=${KEY_ID}&model=fast-chat&status=error`
const DEFAULTS = {
  apiKeyId: undefined,
  model: undefined,
  status: undefined,
  page: 1,
}

function renderParams(search = '') {
  return renderHook(
    () => {
      const [filters, actions] = useFilterParams()
      const [range, setRange] = useRangeParams('UTC')
      return {
        filters,
        ...actions,
        range,
        setRange,
        search: useLocation().search,
        action: useNavigationType(),
        navigate: useNavigate(),
      }
    },
    {
      wrapper: ({ children }: { children: ReactNode }) => (
        <MemoryRouter initialEntries={[`/usage?${search}`]}>
          {children}
        </MemoryRouter>
      ),
    },
  )
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date('2026-12-13T12:00:00Z'))
})

afterEach(() => vi.useRealTimers())

describe('useFilterParams reading', () => {
  it('defaults to no filters on page 1', () => {
    const { result } = renderParams()

    expect(result.current.filters).toEqual(DEFAULTS)
  })

  it('reads every parameter', () => {
    const { result } = renderParams(`${FILTERED}&page=3`)

    expect(result.current.filters).toEqual({
      apiKeyId: KEY_ID,
      model: 'fast-chat',
      status: 'error',
      page: 3,
    })
  })

  it.each([
    'key=abc',
    'key=',
    'model=',
    'status=failed',
    'status=OK',
    'page=0',
    'page=-2',
    'page=1.5',
    'page=2e3',
    'page=abc',
    'page=99999999999999999999',
  ])('falls back to the default for %s', (search) => {
    const { result } = renderParams(search)

    expect(result.current.filters).toEqual(DEFAULTS)
  })
})

describe('useFilterParams updating', () => {
  it('replaces the entry, returns to page 1 and keeps other params', () => {
    const { result } = renderParams('metric=requests&page=4')

    act(() => result.current.setFilters({ status: 'ok' }))

    expect(result.current.search).toBe('?metric=requests&status=ok')
    expect(result.current.action).toBe('REPLACE')
    expect(result.current.filters).toEqual({ ...DEFAULTS, status: 'ok' })
  })

  it('sets several filters at once', () => {
    const { result } = renderParams()

    act(() =>
      result.current.setFilters({ apiKeyId: KEY_ID, model: 'fast-chat' }),
    )

    expect(result.current.search).toBe(`?key=${KEY_ID}&model=fast-chat`)
  })

  it('removes a filter set to undefined and leaves the others', () => {
    const { result } = renderParams(FILTERED)

    act(() => result.current.setFilters({ model: undefined }))

    expect(result.current.search).toBe(`?key=${KEY_ID}&status=error`)
  })

  it('stays on the page when no filter changes', () => {
    const { result } = renderParams('status=ok&page=4')

    act(() => result.current.setFilters({ status: 'ok' }))

    expect(result.current.filters.page).toBe(4)
  })

  it('pushes a page change, so Back returns to the earlier page', async () => {
    const { result } = renderParams('status=ok')

    act(() => result.current.setPage(2))

    expect(result.current.search).toBe('?status=ok&page=2')
    expect(result.current.action).toBe('PUSH')

    await act(async () => {
      await result.current.navigate(-1)
    })

    expect(result.current.filters.page).toBe(1)
  })

  it('leaves page 1 out of the URL', () => {
    const { result } = renderParams('page=2')

    act(() => result.current.setPage(1))

    expect(result.current.search).toBe('')
  })
})

describe('the date range and the page', () => {
  it('returns to page 1 when the range changes, keeping filters', () => {
    const { result } = renderParams('status=ok&page=4')

    act(() =>
      result.current.setRange(
        { from: '2026-12-01', to: '2026-12-13' },
        { replace: false },
      ),
    )

    expect(result.current.search).toBe(
      '?status=ok&from=2026-12-01&to=2026-12-13',
    )
  })

  it('stays on the page when the same range is chosen again', () => {
    const { result } = renderParams('page=4')

    act(() => result.current.setRange(result.current.range, { replace: true }))

    expect(result.current.filters.page).toBe(4)
  })
})
