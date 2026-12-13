import type { HttpHandler } from 'msw'
import { setupServer } from 'msw/node'

import { handlers } from './handlers'

export const server = setupServer(...handlers)

/** Replace handlers for the current test only; the setup file resets them. */
export function overrideHandlers(...overrides: HttpHandler[]): void {
  server.use(...overrides)
}
