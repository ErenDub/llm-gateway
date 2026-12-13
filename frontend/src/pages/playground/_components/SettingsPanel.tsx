import { Card, CardContent, CardHeader, CardTitle } from '@/ui/primitives/card'

import { ApiKeyField } from './ApiKeyField'
import { ModelField } from './ModelField'
import { NumberField } from './NumberField'
import { StreamToggle } from './StreamToggle'
import { maxTokensError, temperatureError } from '@/lib/playground/params'

interface SettingsPanelProps {
  apiKey: Parameters<typeof ApiKeyField>[0]
  model: Parameters<typeof ModelField>[0]
  temperature: string
  onTemperatureChange: (value: string) => void
  maxTokens: string
  onMaxTokensChange: (value: string) => void
  stream: Parameters<typeof StreamToggle>[0]
}

export function SettingsPanel(props: SettingsPanelProps) {
  const { model, temperature, maxTokens } = props

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h2>Settings</h2>
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-6">
        <ApiKeyField {...props.apiKey} />
        <ModelField {...model} />
        <NumberField
          id="playground-temperature"
          label="Temperature"
          value={temperature}
          onChange={props.onTemperatureChange}
          error={temperatureError(temperature)}
          min={0}
          max={2}
          step={0.1}
        />
        <NumberField
          id="playground-max-tokens"
          label="Max tokens"
          value={maxTokens}
          onChange={props.onMaxTokensChange}
          error={maxTokensError(maxTokens)}
          min={1}
          max={4096}
          step={1}
        />
        <StreamToggle {...props.stream} />
      </CardContent>
    </Card>
  )
}
