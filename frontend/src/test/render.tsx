import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement, ReactNode } from 'react'
import { MemoryRouter } from 'react-router'

import { setAdminToken } from '@/auth/adminToken'
import { TooltipProvider } from '@/ui/primitives/tooltip'

import { ADMIN_TOKEN } from './handlers'

function testClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
}

/**
 * Render as a signed-in admin, with a fresh cache that never retries. Pass the
 * app's client to test what its global error handling does. `route` is the
 * starting URL.
 */
export function renderWithProviders(
  ui: ReactElement,
  client = testClient(),
  route = '/',
) {
  setAdminToken(ADMIN_TOKEN)

  function Providers({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={client}>
        <TooltipProvider>
          <MemoryRouter initialEntries={[route]}>{children}</MemoryRouter>
        </TooltipProvider>
      </QueryClientProvider>
    )
  }

  return render(ui, { wrapper: Providers })
}
