import { useState } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'

import { useCreateApiKey } from '@/api/queries'
import { savePlaygroundKey } from '@/auth/playgroundKey'
import { Dialog, DialogContent } from '@/ui/primitives/dialog'

import { CreateKeyForm } from './CreateKeyForm'
import { DiscardKeyAlert } from './DiscardKeyAlert'
import { NewKeySecret } from './NewKeySecret'

/**
 * Mount it to open it. Unmounting on close discards everything it holds,
 * including the plain key.
 */
export function CreateKeyDialog({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate()
  const create = useCreateApiKey()
  const [secret, setSecret] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [confirming, setConfirming] = useState(false)
  // There is no DialogTrigger, so remember where to put focus back.
  const [opener] = useState(() => document.activeElement)

  function createKey(name: string): void {
    create.mutate(
      { name },
      {
        onSuccess: (created) => {
          setSecret(created.key)
          // Leaves this component's state as the only holder of the key.
          create.reset()
          toast.success(`Key '${created.name}' created`)
        },
      },
    )
  }

  function requestClose(): void {
    // Closing mid-request would create a key whose secret nobody sees.
    if (create.isPending) return
    if (secret !== null && !copied) setConfirming(true)
    else onClose()
  }

  function openInPlayground(key: string): void {
    savePlaygroundKey(key)
    onClose()
    void navigate('/playground')
  }

  return (
    <Dialog open onOpenChange={(open) => !open && requestClose()}>
      <DialogContent
        className="sm:max-w-md"
        onCloseAutoFocus={(event) => {
          event.preventDefault()
          if (opener instanceof HTMLElement) opener.focus()
        }}
      >
        {secret === null ? (
          <CreateKeyForm
            pending={create.isPending}
            error={create.error}
            onSubmit={createKey}
            onCancel={requestClose}
          />
        ) : (
          <NewKeySecret
            secret={secret}
            onCopied={() => setCopied(true)}
            onUseInPlayground={() => openInPlayground(secret)}
            onDone={requestClose}
          />
        )}
        <DiscardKeyAlert
          open={confirming}
          onOpenChange={setConfirming}
          onConfirm={onClose}
        />
      </DialogContent>
    </Dialog>
  )
}
