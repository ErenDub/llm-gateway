import { PlusIcon } from 'lucide-react'

import { Button } from '@/components/ui/button'

export function CreateKeyButton({ onClick }: { onClick: () => void }) {
  return (
    <Button onClick={onClick}>
      <PlusIcon aria-hidden />
      Create key
    </Button>
  )
}
