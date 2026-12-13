import { afterEach, describe, expect, it } from 'vitest'

import { clearAdminToken, getAdminToken, setAdminToken } from './adminToken'

afterEach(() => {
  localStorage.clear()
})

describe('admin token store', () => {
  it('sets, gets and clears the token', () => {
    expect(getAdminToken()).toBeNull()

    setAdminToken('test-token')
    expect(getAdminToken()).toBe('test-token')
    expect(localStorage.getItem('llm-gateway.adminToken')).toBe('test-token')

    clearAdminToken()
    expect(getAdminToken()).toBeNull()
  })
})
