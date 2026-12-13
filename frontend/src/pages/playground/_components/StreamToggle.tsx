import { Label } from '@/ui/primitives/label'
import { Switch } from '@/ui/primitives/switch'

interface StreamToggleProps {
  checked: boolean
  onChange: (checked: boolean) => void
  disabled: boolean
}

export function StreamToggle(props: StreamToggleProps) {
  return (
    <div className="flex items-center justify-between gap-3">
      <Label htmlFor="playground-stream">Stream response</Label>
      <Switch
        id="playground-stream"
        checked={props.checked}
        onCheckedChange={props.onChange}
        disabled={props.disabled}
      />
    </div>
  )
}
