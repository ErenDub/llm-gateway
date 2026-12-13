import { QueryClientProvider } from '@tanstack/react-query'
import { ReactQueryDevtools } from '@tanstack/react-query-devtools'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'

import { queryClient } from '@/api/queryClient'
import { AdminGate } from '@/auth/AdminGate'
import { Toaster } from '@/ui/primitives/sonner'
import { TooltipProvider } from '@/ui/primitives/tooltip'

import './index.css'
import App from './App.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <AdminGate>
          <BrowserRouter>
            <App />
          </BrowserRouter>
        </AdminGate>
        {/* No theme switching yet: keep toasts light like the rest of the app. */}
        <Toaster theme="light" />
      </TooltipProvider>
      {/* Renders nothing and is left out of the bundle in production. */}
      <ReactQueryDevtools initialIsOpen={false} />
    </QueryClientProvider>
  </StrictMode>,
)
