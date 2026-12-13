import { useState } from 'react'
import { flushSync } from 'react-dom'

import { useCatalog, useChatCompletion } from '@/api/queries'
import { usePlaygroundKey } from '@/auth/playgroundKey'
import { PageHeader } from '@/components/PageHeader'
import { buildRequest } from '@/features/playground/buildRequest'
import { Composer } from '@/features/playground/Composer'
import { maxTokensError, temperatureError } from '@/features/playground/params'
import { ResponsePanel } from '@/features/playground/ResponsePanel'
import { sendBlocker } from '@/features/playground/sendBlocker'
import { SettingsPanel } from '@/features/playground/SettingsPanel'

const DEFAULT_ALIAS = 'fast-chat'

/** The chosen alias, or the default until there is a usable choice. */
function useSelectedAlias() {
  const catalog = useCatalog()
  const [choice, onSelect] = useState<string | null>(null)
  const aliases = catalog.data?.data ?? []
  const selected =
    aliases.find((alias) => alias.name === choice) ??
    aliases.find((alias) => alias.name === DEFAULT_ALIAS) ??
    aliases[0]
  return { catalog, selected, onSelect }
}

export function PlaygroundPage() {
  const [key] = usePlaygroundKey()
  const model = useSelectedAlias()
  const [temperature, setTemperature] = useState('0.7')
  const [maxTokens, setMaxTokens] = useState('512')
  const [system, setSystem] = useState('')
  const [user, setUser] = useState('')
  const chat = useChatCompletion(key)
  const [changingKey, setChangingKey] = useState(false)

  const blocker = sendBlocker({
    hasKey: key !== null,
    hasModel: model.selected !== undefined,
    validParams:
      !temperatureError(temperature) && !maxTokensError(maxTokens),
    userMessage: user,
    pending: chat.isPending,
  })

  function send(): void {
    // The blocker rules this out; the check narrows the type.
    if (!model.selected) return
    const form = { system, user, temperature, maxTokens }
    chat.mutate(buildRequest({ model: model.selected.name, ...form }))
  }

  function changeKey(): void {
    // Rendered at once, so that the field exists to be focused.
    flushSync(() => setChangingKey(true))
    document.getElementById('playground-key')?.focus()
  }

  return (
    <>
      <PageHeader
        title="Playground"
        description="Send test prompts to a model alias and see the response."
      />
      <div className="grid items-start gap-6 lg:grid-cols-[20rem_minmax(0,1fr)]">
        <SettingsPanel
          apiKey={{
            changing: changingKey,
            onChangingChange: setChangingKey,
          }}
          model={model}
          temperature={temperature}
          onTemperatureChange={setTemperature}
          maxTokens={maxTokens}
          onMaxTokensChange={setMaxTokens}
        />
        <div className="flex flex-col gap-6">
          <Composer
            system={system}
            onSystemChange={setSystem}
            user={user}
            onUserChange={setUser}
            blocker={blocker}
            pending={chat.isPending}
            onSend={send}
          />
          <ResponsePanel chat={chat} onChangeKey={changeKey} />
        </div>
      </div>
    </>
  )
}
