import { SearchXIcon } from 'lucide-react'
import { Link } from 'react-router'

import { EmptyState } from '@/components/states/EmptyState'
import { Button } from '@/components/ui/button'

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
