import { useQueryClient } from '@tanstack/react-query'
import { LogOutIcon } from 'lucide-react'

import { clearAdminToken } from '@/auth/adminToken'
import { Button } from '@/ui/primitives/button'

export function LogOutButton() {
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
