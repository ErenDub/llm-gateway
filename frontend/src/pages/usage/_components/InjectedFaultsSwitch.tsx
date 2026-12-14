import { InfoIcon } from 'lucide-react'
import { useId } from 'react'

import { Button } from '@/ui/primitives/button'
import { Label } from '@/ui/primitives/label'
import { Switch } from '@/ui/primitives/switch'
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from '@/ui/primitives/tooltip'

interface InjectedFaultsSwitchProps {
  checked: boolean
  onChange: (checked: boolean) => void
}

export function InjectedFaultsSwitch(props: InjectedFaultsSwitchProps) {
  const id = useId()

  return (
    <div className="flex items-center gap-2">
      <Switch
        id={id}
        checked={props.checked}
        onCheckedChange={props.onChange}
      />
      <Label htmlFor={id}>Include injected faults</Label>
      {/* Its own control: a tooltip on the switch would take over its state. */}
      <Tooltip>
        <TooltipTrigger asChild>
          <Button
            variant="ghost"
            size="icon-xs"
            aria-label="About injected faults"
          >
            <InfoIcon aria-hidden />
          </Button>
        </TooltipTrigger>
        <TooltipContent>
          Faults injected through /admin/faults for demos. Turn off to see real
          upstream failures only.
        </TooltipContent>
      </Tooltip>
    </div>
  )
}
