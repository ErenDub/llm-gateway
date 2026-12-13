import type { FormEvent, KeyboardEvent } from 'react'

import { Card, CardContent } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'

import { SendButton } from './SendButton'

interface ComposerProps {
  system: string
  onSystemChange: (value: string) => void
  user: string
  onUserChange: (value: string) => void
  /** Why sending is not possible yet, or null if it is. */
  blocker: string | null
  pending: boolean
  onSend: () => void
}

export function Composer(props: ComposerProps) {
  const { system, user, blocker, onSend } = props

  function handleSubmit(event: FormEvent): void {
    event.preventDefault()
    if (blocker === null) onSend()
  }

  function handleKeyDown(event: KeyboardEvent<HTMLFormElement>): void {
    const shortcut = event.key === 'Enter' && (event.metaKey || event.ctrlKey)
    if (!shortcut || event.repeat || event.nativeEvent.isComposing) return
    event.preventDefault()
    event.currentTarget.requestSubmit()
  }

  return (
    <Card>
      <CardContent>
        <form
          onSubmit={handleSubmit}
          onKeyDown={handleKeyDown}
          className="flex flex-col gap-4"
        >
          <div className="flex flex-col gap-2">
            <Label htmlFor="playground-system">System message (optional)</Label>
            <Textarea
              id="playground-system"
              placeholder="You are a helpful assistant."
              value={system}
              onChange={(event) => props.onSystemChange(event.target.value)}
            />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="playground-user">User message</Label>
            <Textarea
              id="playground-user"
              className="min-h-32"
              aria-required
              value={user}
              onChange={(event) => props.onUserChange(event.target.value)}
            />
          </div>
          <div className="flex items-center justify-end gap-3">
            <span className="text-sm text-muted-foreground">
              ⌘/Ctrl+Enter to send
            </span>
            <SendButton blocker={blocker} pending={props.pending} />
          </div>
        </form>
      </CardContent>
    </Card>
  )
}
