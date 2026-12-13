import { useQueryClient } from '@tanstack/react-query'
import {
  ChartColumnIcon,
  KeyRoundIcon,
  LogOutIcon,
  MessageSquareIcon,
} from 'lucide-react'
import { NavLink, Outlet, useLocation } from 'react-router'

import { clearAdminToken } from '@/auth/adminToken'
import { HealthBadge } from '@/components/HealthBadge'
import { RouteErrorBoundary } from '@/components/RouteErrorBoundary'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

const NAV_ITEMS = [
  { to: '/keys', label: 'API keys', icon: KeyRoundIcon },
  { to: '/playground', label: 'Playground', icon: MessageSquareIcon },
  { to: '/usage', label: 'Usage', icon: ChartColumnIcon },
]

function navLinkClass({ isActive }: { isActive: boolean }): string {
  return cn(
    'flex items-center gap-2 rounded-md px-3 py-2 text-sm font-medium',
    isActive
      ? 'bg-accent text-accent-foreground'
      : 'text-muted-foreground hover:bg-accent/50 hover:text-foreground',
  )
}

function LogOutButton() {
  const queryClient = useQueryClient()

  function logOut(): void {
    clearAdminToken()
    // Cached admin data must not show up in the next session.
    queryClient.clear()
  }

  return (
    <Button variant="ghost" size="sm" onClick={logOut}>
      <LogOutIcon aria-hidden />
      Log out
    </Button>
  )
}

/** Sidebar on wide screens, top bar on narrow ones. */
export function AppLayout() {
  const { pathname } = useLocation()

  return (
    <div className="flex min-h-svh flex-col md:flex-row">
      <header className="flex flex-wrap items-center gap-4 border-b p-4 md:w-60 md:flex-col md:items-stretch md:border-r md:border-b-0">
        <span className="font-semibold">LLM Gateway Console</span>
        <nav aria-label="Main" className="flex gap-1 md:flex-col">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} className={navLinkClass}>
              <Icon className="size-4" aria-hidden />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-2 md:mt-auto md:ml-0 md:flex-col md:items-start">
          <HealthBadge />
          <LogOutButton />
        </div>
      </header>
      <main className="min-w-0 flex-1 p-8">
        {/* Keyed by path so an error on one page clears when you leave it. */}
        <RouteErrorBoundary key={pathname}>
          <Outlet />
        </RouteErrorBoundary>
      </main>
    </div>
  )
}
