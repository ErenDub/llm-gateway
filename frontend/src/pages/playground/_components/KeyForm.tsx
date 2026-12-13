import { EyeIcon, EyeOffIcon } from 'lucide-react'
import { type FormEvent, useRef, useState } from 'react'
import { Link } from 'react-router'

import { Button } from '@/ui/primitives/button'
import { Input } from '@/ui/primitives/input'
import { Label } from '@/ui/primitives/label'

interface KeyFormProps {
  onSave: (key: string) => void
  /** Absent when there is no saved key to go back to. */
  onCancel?: () => void
}

export function KeyForm({ onSave, onCancel }: KeyFormProps) {
  const input = useRef<HTMLInputElement>(null)
  const [visible, setVisible] = useState(false)
  const [filled, setFilled] = useState(false)

  function handleSubmit(event: FormEvent): void {
    event.preventDefault()
    const key = input.current?.value.trim()
    if (key) onSave(key)
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-2">
      <Label htmlFor="playground-key">API key</Label>
      <div className="flex gap-2">
        <Input
          ref={input}
          id="playground-key"
          type={visible ? 'text' : 'password'}
          autoComplete="off"
          spellCheck={false}
          // No `value` prop: React would mirror the key into the DOM attribute.
          onChange={(event) => setFilled(event.target.value.trim() !== '')}
          aria-describedby="playground-key-hint"
        />
        <Button
          type="button"
          variant="outline"
          size="icon"
          aria-label={visible ? 'Hide key' : 'Show key'}
          onClick={() => setVisible(!visible)}
        >
          {visible ? <EyeOffIcon aria-hidden /> : <EyeIcon aria-hidden />}
        </Button>
      </div>
      <p id="playground-key-hint" className="text-sm text-muted-foreground">
        Paste a gateway key, or create one on the{' '}
        <Link to="/keys" className="underline underline-offset-4">
          API keys page
        </Link>
      </p>
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={!filled}>
          Use key
        </Button>
        {onCancel && (
          <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        )}
      </div>
    </form>
  )
}
