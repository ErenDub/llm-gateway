import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import {
  afterAll,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from 'vitest'

import {
  apiKey,
  CATALOG_URL,
  errorResponse,
  gateway,
  KEYS_URL,
} from '@/test/handlers'
import { renderWithProviders } from '@/test/render'
import { overrideHandlers } from '@/test/server'

import type { Filters } from '../_hooks/useFilterParams'
import { RequestFilters } from './RequestFilters'

const ACTIVE = apiKey({ id: 'key-1', name: 'billing', prefix: 'gw_abc' })
const REVOKED = apiKey({
  id: 'key-2',
  name: 'old',
  prefix: 'gw_def',
  status: 'revoked',
})

const onChange = vi.fn<(changes: Filters) => void>()

// jsdom lacks what Radix uses to place the select list.
beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn()
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    },
  )
})

afterAll(() => vi.unstubAllGlobals())

beforeEach(() => {
  onChange.mockReset()
  gateway.keys = [ACTIVE, REVOKED]
})

function renderFilters(value: Filters = {}) {
  renderWithProviders(<RequestFilters value={value} onChange={onChange} />)
}

const select = (name: string) =>
  screen.getByRole<HTMLButtonElement>('combobox', { name })
const ready = () =>
  waitFor(() => {
    expect(select('Key').disabled).toBe(false)
    expect(select('Model').disabled).toBe(false)
  })

function open(name: string) {
  fireEvent.keyDown(select(name), { key: 'ArrowDown' })
  return screen.getAllByRole('option').map((option) => option.textContent)
}

const choose = (option: string) =>
  fireEvent.keyDown(screen.getByRole('option', { name: option }), {
    key: 'Enter',
  })

const status = (name: string) =>
  within(screen.getByRole('group', { name: 'Status' })).getByRole('button', {
    name,
  })
const reset = () => screen.queryByRole('button', { name: 'Reset filters' })

describe('RequestFilters key', () => {
  it('lists every key, marking revoked ones', async () => {
    renderFilters()
    await ready()

    expect(select('Key').textContent).toBe('All keys')
    expect(open('Key')).toEqual([
      'All keys',
      'billing · gw_abc',
      'old · gw_def (revoked)',
    ])
  })

  it('reports the chosen key by id, and All as undefined', async () => {
    renderFilters({ apiKeyId: 'key-1' })
    await ready()
    expect(select('Key').textContent).toBe('billing · gw_abc')

    open('Key')
    choose('old · gw_def (revoked)')
    expect(onChange).toHaveBeenLastCalledWith({ apiKeyId: 'key-2' })

    open('Key')
    choose('All keys')
    expect(onChange).toHaveBeenLastCalledWith({ apiKeyId: undefined })
  })

  it('names a selected key that is not in the list', async () => {
    renderFilters({ apiKeyId: 'gone' })
    await ready()

    expect(select('Key').textContent).toBe('Unknown key')
  })
})

describe('RequestFilters model', () => {
  it('lists the catalog aliases and reports the choice', async () => {
    renderFilters()
    await ready()

    expect(select('Model').textContent).toBe('All models')
    expect(open('Model')).toEqual(['All models', 'smart-chat', 'fast-chat'])
    choose('fast-chat')

    expect(onChange).toHaveBeenLastCalledWith({ model: 'fast-chat' })
  })

  it('keeps naming an alias that left the catalog', async () => {
    renderFilters({ model: 'retired-chat' })
    await ready()

    expect(select('Model').textContent).toBe('retired-chat')
  })
})

describe('RequestFilters status', () => {
  it.each([
    [undefined, 'All'],
    ['ok' as const, 'OK'],
    ['error' as const, 'Errors'],
  ])('presses the button for status %s', (value, name) => {
    renderFilters({ status: value })

    for (const option of ['All', 'OK', 'Errors']) {
      expect(status(option).getAttribute('aria-pressed')).toBe(
        String(option === name),
      )
    }
  })

  it.each([
    ['All', undefined],
    ['OK', 'ok'],
    ['Errors', 'error'],
  ])('reports %s', (name, value) => {
    renderFilters()

    fireEvent.click(status(name))

    expect(onChange).toHaveBeenLastCalledWith({ status: value })
  })
})

describe('RequestFilters reset', () => {
  it('is hidden while no filter is active', () => {
    renderFilters()

    expect(reset()).toBeNull()
  })

  it.each<Filters>([
    { apiKeyId: 'key-1' },
    { model: 'fast-chat' },
    { status: 'ok' },
  ])('clears every filter when %j is active', (value) => {
    renderFilters(value)

    fireEvent.click(reset()!)

    expect(onChange).toHaveBeenCalledExactlyOnceWith({
      apiKeyId: undefined,
      model: undefined,
      status: undefined,
    })
  })
})

describe('RequestFilters lists', () => {
  it('disables the selects while they load', () => {
    renderFilters()

    expect(select('Key').disabled).toBe(true)
    expect(select('Model').disabled).toBe(true)
  })

  function failLists() {
    const fail = () => errorResponse(500, 'Boom.')
    overrideHandlers(http.get(KEYS_URL, fail), http.get(CATALOG_URL, fail))
  }

  it('offers only All when they fail', async () => {
    failLists()
    renderFilters()
    await ready()

    expect(open('Key')).toEqual(['All keys'])
    choose('All keys')
    expect(open('Model')).toEqual(['All models'])
  })

  it('can still clear a selected filter when they fail', async () => {
    failLists()
    renderFilters({ apiKeyId: 'key-1' })
    await ready()

    open('Key')
    choose('All keys')

    expect(onChange).toHaveBeenLastCalledWith({ apiKeyId: undefined })
  })

  it('offers only All when there is nothing to list', async () => {
    overrideHandlers(http.get(KEYS_URL, () => HttpResponse.json({ data: [] })))
    renderFilters()
    await ready()

    expect(open('Key')).toEqual(['All keys'])
  })
})
