import { TriangleAlertIcon } from 'lucide-react'
import { useRef, useState } from 'react'

import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import {
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'

type CopyState = 'idle' | 'copied' | 'manual'

interface NewKeySecretProps {
  secret: string
  onCopied: () => void
  onUseInPlayground: () => void
  onDone: () => void
}

export function NewKeySecret(props: NewKeySecretProps) {
  const { secret, onCopied, onUseInPlayground, onDone } = props
  const inputRef = useRef<HTMLInputElement>(null)
  const [copyState, setCopyState] = useState<CopyState>('idle')

  function markCopied(): void {
    setCopyState('copied')
    onCopied()
  }

  async function copy(): Promise<void> {
    try {
      // Throws too where the clipboard API is missing, e.g. on plain HTTP.
      await navigator.clipboard.writeText(secret)
      markCopied()
    } catch {
      inputRef.current?.focus()
      inputRef.current?.select()
      setCopyState('manual')
    }
  }

  // A copy by keyboard or menu counts too, if it took the whole key.
  function handleManualCopy(): void {
    const input = inputRef.current
    if (input?.selectionStart === 0 && input.selectionEnd === secret.length) {
      markCopied()
    }
  }

  return (
    <>
      <DialogHeader>
        <DialogTitle>Your new API key</DialogTitle>
        <DialogDescription>Copy it before you close this.</DialogDescription>
      </DialogHeader>
      <div className="flex gap-2">
        <Input
          ref={inputRef}
          readOnly
          value={secret}
          aria-label="API key"
          className="font-mono"
          onFocus={(event) => event.currentTarget.select()}
          onCopy={handleManualCopy}
        />
        <Button autoFocus onClick={() => void copy()}>
          {copyState === 'copied' ? 'Copied ✓' : 'Copy'}
        </Button>
      </div>
      {copyState === 'manual' && (
        <p role="status">
          Could not copy automatically. The key is selected: press Cmd/Ctrl+C.
        </p>
      )}
      <Alert>
        <TriangleAlertIcon aria-hidden />
        <AlertDescription>
          This is the only time the full key is shown. Store it somewhere safe.
        </AlertDescription>
      </Alert>
      <DialogFooter>
        <Button variant="outline" onClick={onUseInPlayground}>
          Use in Playground
        </Button>
        <Button onClick={onDone}>Done</Button>
      </DialogFooter>
    </>
  )
}
