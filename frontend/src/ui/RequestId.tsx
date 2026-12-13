import { CopyIcon } from 'lucide-react'
import { toast } from 'sonner'

import { Button } from '@/ui/primitives/button'

async function copy(text: string): Promise<void> {
  try {
    // `clipboard` is undefined on plain-http origins other than localhost.
    await navigator.clipboard.writeText(text)
    toast.success('Request ID copied')
  } catch {
    toast.error('Could not copy. Select the ID and copy it manually.')
  }
}

export function RequestId({ id }: { id: string }) {
  return (
    <span className="flex flex-wrap items-center gap-1 text-xs">
      Request ID: <code className="break-all select-all">{id}</code>
      <Button
        variant="ghost"
        size="icon-xs"
        aria-label="Copy request ID"
        onClick={() => void copy(id)}
      >
        <CopyIcon aria-hidden />
      </Button>
    </span>
  )
}
