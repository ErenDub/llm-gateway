import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement, ReactNode } from 'react'
import { MemoryRouter } from 'react-router'

import { setAdminToken } from '@/auth/adminToken'
import { TooltipProvider } from '@/components/ui/tooltip'

import { ADMIN_TOKEN } from './handlers'

/** Render as a signed-in admin, with a fresh cache that never retries. */
export function renderWithProviders(ui: ReactElement) {
  setAdminToken(ADMIN_TOKEN)
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })

  function Providers({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={client}>
        <TooltipProvider>
          <MemoryRouter>{children}</MemoryRouter>
        </TooltipProvider>
      </QueryClientProvider>
    )
  }

  return render(ui, { wrapper: Providers })
}
