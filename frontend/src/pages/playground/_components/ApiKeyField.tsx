import { maskKey, usePlaygroundKey } from '@/auth/playgroundKey'
import { Button } from '@/ui/primitives/button'

import { KeyForm } from './KeyForm'

interface ApiKeyFieldProps {
  /** Whether a saved key is being replaced. */
  changing: boolean
  onChangingChange: (changing: boolean) => void
}

export function ApiKeyField(props: ApiKeyFieldProps) {
  const { changing, onChangingChange } = props
  const [key, setKey, clearKey] = usePlaygroundKey()

  function save(next: string): void {
    setKey(next)
    onChangingChange(false)
  }

  if (key === null) return <KeyForm onSave={save} />
  if (changing) {
    return <KeyForm onSave={save} onCancel={() => onChangingChange(false)} />
  }
  return (
    <div className="flex flex-col gap-2">
      <span className="text-sm font-medium">API key</span>
      <code className="text-sm">{maskKey(key)}</code>
      <div className="flex gap-2">
        <Button size="sm" variant="outline" onClick={() => onChangingChange(true)}>
          Change
        </Button>
        <Button size="sm" variant="ghost" onClick={clearKey}>
          Clear
        </Button>
      </div>
    </div>
  )
}
