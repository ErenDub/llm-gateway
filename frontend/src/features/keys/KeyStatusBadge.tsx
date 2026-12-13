import type { ApiKeyOut } from '@/api/client'
import { Badge } from '@/components/ui/badge'

export function KeyStatusBadge({ status }: { status: ApiKeyOut['status'] }) {
  const active = status === 'active'
  return (
    <Badge variant={active ? 'default' : 'outline'}>
      {active ? 'Active' : 'Revoked'}
    </Badge>
  )
}
