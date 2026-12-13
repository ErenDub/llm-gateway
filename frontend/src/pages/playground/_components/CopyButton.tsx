import { useState } from 'react'

import { Button } from '@/ui/primitives/button'

const COPY_LABELS = {
  idle: 'Copy response',
  copied: 'Copied ✓',
  failed: 'Copy response',
}

export function CopyButton({ text }: { text: string }) {
  const [state, setState] = useState<keyof typeof COPY_LABELS>('idle')

  async function copy(): Promise<void> {
    try {
      // Throws too where the clipboard API is missing, e.g. on plain HTTP.
      await navigator.clipboard.writeText(text)
      setState('copied')
    } catch {
      setState('failed')
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-3">
      <Button variant="outline" size="sm" onClick={() => void copy()}>
        {COPY_LABELS[state]}
      </Button>
      {state === 'failed' && (
        <p role="status">Could not copy. Select the text and copy it.</p>
      )}
    </div>
  )
}
