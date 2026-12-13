import { Loader2Icon } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { ApiError, type ApiKeyOut } from '@/api/client'
import { useRevokeApiKey } from '@/api/queries'
import { clearPlaygroundKey } from '@/auth/playgroundKey'
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'

// Long enough to copy the request ID.
const ERROR_TOAST_MS = 10_000

function showRevokeError(error: unknown): void {
  // Other errors are internal and may quote sensitive values.
  const known = error instanceof ApiError ? error : null
  toast.error(known?.message ?? 'Could not revoke the key.', {
    description: known?.requestId && `Request ID: ${known.requestId}`,
    duration: ERROR_TOAST_MS,
  })
}

/** The Revoke button of one key, with its confirmation. */
export function RevokeKeyButton({ apiKey }: { apiKey: ApiKeyOut }) {
  const [open, setOpen] = useState(false)
  const { mutateAsync, isPending } = useRevokeApiKey()

  // Uses the promise: these still run if the refreshed list removes this row.
  async function revoke(): Promise<void> {
    try {
      await mutateAsync(apiKey.id)
      clearPlaygroundKey(apiKey.prefix)
      toast.success(`Key '${apiKey.name}' revoked`)
    } catch (error) {
      showRevokeError(error)
    }
    setOpen(false)
  }

  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => !isPending && setOpen(next)}
    >
      <AlertDialogTrigger asChild>
        <Button
          variant="destructive"
          size="sm"
          aria-label={`Revoke ${apiKey.name}`}
        >
          Revoke
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle className="wrap-anywhere">
            Revoke '{apiKey.name}'?
          </AlertDialogTitle>
          <AlertDialogDescription>
            Apps using this key will start getting 401 errors. This can't be
            undone.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel disabled={isPending}>Cancel</AlertDialogCancel>
          {/* Not AlertDialogAction, which would close before the request ends. */}
          <Button
            variant="destructive"
            disabled={isPending}
            onClick={() => void revoke()}
          >
            {isPending && <Loader2Icon className="animate-spin" aria-hidden />}
            {isPending ? 'Revoking…' : 'Revoke'}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
