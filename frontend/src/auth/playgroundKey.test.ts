import { act, renderHook } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import {
  clearPlaygroundKey,
  maskKey,
  savePlaygroundKey,
  usePlaygroundKey,
} from './playgroundKey'

const KEY = 'gw_aB3x0123456789abcdefghij6UI'

describe('usePlaygroundKey', () => {
  it('sets and clears the key in sessionStorage', () => {
    const { result } = renderHook(() => usePlaygroundKey())
    expect(result.current[0]).toBeNull()

    act(() => result.current[1](KEY))
    expect(result.current[0]).toBe(KEY)
    expect(sessionStorage.getItem('llm-gateway.playgroundKey')).toBe(KEY)

    act(() => result.current[2]())
    expect(result.current[0]).toBeNull()
    expect(sessionStorage.length).toBe(0)
  })

  it('follows changes made outside the hook', () => {
    const { result } = renderHook(() => usePlaygroundKey())

    act(() => savePlaygroundKey(KEY))
    expect(result.current[0]).toBe(KEY)

    act(() => clearPlaygroundKey('gw_aB3x'))
    expect(result.current[0]).toBeNull()
  })
})

describe('maskKey', () => {
  it('keeps only the start and the end', () => {
    expect(maskKey(KEY)).toBe('gw_aB3x…6UI')
  })

  it('hides a key too short to mask', () => {
    expect(maskKey('gw_aB3x6UI')).toBe('…')
  })
})
