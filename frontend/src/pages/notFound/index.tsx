import { SearchXIcon } from 'lucide-react'
import { Link } from 'react-router'

import { EmptyState } from '@/ui/EmptyState'
import { Button } from '@/ui/primitives/button'

export function NotFoundPage() {
  return (
    <EmptyState
      icon={SearchXIcon}
      title="Page not found"
      description="There is nothing at this address."
      action={
        <Button asChild variant="outline">
          <Link to="/">Go to home</Link>
        </Button>
      }
    />
  )
}
