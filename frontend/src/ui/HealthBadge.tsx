import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '@/api/client'
import { Badge } from '@/ui/primitives/badge'
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from '@/ui/primitives/tooltip'
import { apiBaseUrlLabel } from '@/config'

const POLL_MS = 30_000
const TIMEOUT_MS = 10_000

function useGatewayHealth() {
  return useQuery({
    queryKey: ['healthz'],
    queryFn: async ({ signal }) => {
      const { data } = await apiFetch<Record<string, string>>('/healthz', {
        auth: 'none',
        // A gateway that never answers counts as offline.
        signal: AbortSignal.any([signal, AbortSignal.timeout(TIMEOUT_MS)]),
      })
      return data
    },
    refetchInterval: POLL_MS,
    // The gateway is often on localhost, reachable even when the browser is "offline".
    networkMode: 'always',
  })
}

function badgeFor(isPending: boolean, isError: boolean) {
  if (isError) return { label: 'Gateway offline', color: 'bg-red-700' }
  if (isPending) return { label: 'Checking gateway…', color: 'bg-neutral-500' }
  return { label: 'Gateway online', color: 'bg-green-700' }
}

export function HealthBadge() {
  const { isPending, isError } = useGatewayHealth()
  const { label, color } = badgeFor(isPending, isError)

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Badge tabIndex={0} role="status" className={`${color} text-white`}>
          {label}
        </Badge>
      </TooltipTrigger>
      <TooltipContent>{apiBaseUrlLabel}</TooltipContent>
    </Tooltip>
  )
}
