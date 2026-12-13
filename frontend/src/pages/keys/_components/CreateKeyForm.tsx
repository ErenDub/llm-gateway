import { Loader2Icon } from 'lucide-react'
import { type FormEvent, useState } from 'react'

import { ApiError } from '@/api/client'
import { Button } from '@/ui/primitives/button'
import {
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/ui/primitives/dialog'
import { Input } from '@/ui/primitives/input'
import { Label } from '@/ui/primitives/label'

// The same limit as the backend, which counts code points, not UTF-16 units.
const MAX_NAME_LENGTH = 100

function validateName(name: string): string | null {
  if (!name) return 'Name is required.'
  if ([...name].length > MAX_NAME_LENGTH) {
    return `Name must be ${MAX_NAME_LENGTH} characters or fewer.`
  }
  return null
}

function requestMessage(error: Error): string {
  // Other errors are internal and may quote sensitive values.
  return error instanceof ApiError ? error.message : 'Could not create the key.'
}

interface CreateKeyFormProps {
  pending: boolean
  /** Why the last request failed. */
  error: Error | null
  onSubmit: (name: string) => void
  onCancel: () => void
}

export function CreateKeyForm(props: CreateKeyFormProps) {
  const { pending, error, onSubmit, onCancel } = props
  const [name, setName] = useState('')
  const [invalid, setInvalid] = useState<string | null>(null)

  const message = invalid ?? (error ? requestMessage(error) : null)
  const nameRejected =
    invalid !== null || (error instanceof ApiError && error.param === 'name')

  function handleSubmit(event: FormEvent): void {
    event.preventDefault()
    if (pending) return
    const trimmed = name.trim()
    const problem = validateName(trimmed)
    setInvalid(problem)
    if (!problem) onSubmit(trimmed)
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-4">
      <DialogHeader>
        <DialogTitle>Create key</DialogTitle>
        <DialogDescription>
          Name it after the application that will use it.
        </DialogDescription>
      </DialogHeader>
      <div className="flex flex-col gap-2">
        <Label htmlFor="key-name">Name</Label>
        <Input
          id="key-name"
          autoComplete="off"
          value={name}
          onChange={(event) => {
            setName(event.target.value)
            setInvalid(null)
          }}
          aria-invalid={nameRejected}
          aria-describedby={message ? 'key-name-error' : undefined}
        />
        {message && (
          <p id="key-name-error" role="alert" className="text-destructive">
            {message}
          </p>
        )}
      </div>
      <DialogFooter>
        <Button
          type="button"
          variant="outline"
          disabled={pending}
          onClick={onCancel}
        >
          Cancel
        </Button>
        <Button type="submit" disabled={pending}>
          {pending && <Loader2Icon className="animate-spin" aria-hidden />}
          {pending ? 'Creating…' : 'Create'}
        </Button>
      </DialogFooter>
    </form>
  )
}
