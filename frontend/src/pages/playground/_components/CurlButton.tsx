import { TerminalIcon } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import type { ChatCompletionInput } from '@/api/queries'
import { Button } from '@/ui/primitives/button'
import { apiBaseUrl } from '@/config'

import { buildCurl } from '@/lib/playground/buildCurl'

export function CurlButton({ request }: { request: ChatCompletionInput }) {
  // Set when copying fails, so the command can be copied by hand.
  const [fallback, setFallback] = useState<string | null>(null)

  async function copy(): Promise<void> {
    const command = buildCurl(apiBaseUrl, request)
    try {
      await navigator.clipboard.writeText(command)
      setFallback(null)
      toast.success('curl command copied')
    } catch {
      setFallback(command)
      toast.error('Could not copy. Select the command and copy it manually.')
    }
  }

  return (
    <div className="flex flex-col items-start gap-2">
      <Button variant="outline" size="sm" onClick={() => void copy()}>
        <TerminalIcon aria-hidden />
        Copy as curl
      </Button>
      {fallback && (
        <pre className="max-w-full overflow-x-auto rounded-md bg-muted p-3 text-xs select-all">
          {fallback}
        </pre>
      )}
    </div>
  )
}
