import { cleanup } from '@testing-library/react'
import { afterAll, afterEach, beforeAll } from 'vitest'

import { gateway } from './handlers'
import { server } from './server'

// A request with no handler fails instead of reaching a real gateway.
beforeAll(() => server.listen({ onUnhandledFrame: 'error' }))

afterEach(() => {
  cleanup()
  server.resetHandlers()
  gateway.reset()
  localStorage.clear()
  sessionStorage.clear()
})

afterAll(() => server.close())
