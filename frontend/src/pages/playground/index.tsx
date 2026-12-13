import { useState } from 'react'
import { flushSync } from 'react-dom'

import { useCatalog } from '@/api/queries'
import { usePlaygroundKey } from '@/auth/playgroundKey'
import { PageHeader } from '@/ui/PageHeader'
import { buildRequest } from '@/lib/playground/buildRequest'
import { Composer } from './_components/Composer'
import { maxTokensError, temperatureError } from '@/lib/playground/params'
import { ResponsePanel } from './_components/ResponsePanel'
import { sendBlocker } from '@/lib/playground/sendBlocker'
import { SettingsPanel } from './_components/SettingsPanel'
import { StreamingResponse } from './_components/StreamingResponse'
import { usePlaygroundChat } from './_hooks/usePlaygroundChat'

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
  const [useStream, setUseStream] = useState(true)
  const reply = usePlaygroundChat(key)
  const [changingKey, setChangingKey] = useState(false)

  const blocker = sendBlocker({
    hasKey: key !== null,
    hasModel: model.selected !== undefined,
    validParams:
      !temperatureError(temperature) && !maxTokensError(maxTokens),
    userMessage: user,
    pending: reply.pending,
  })

  function send(): void {
    // The blocker rules this out; the check narrows the type.
    if (!model.selected) return
    const form = { system, user, temperature, maxTokens }
    const request = buildRequest({ model: model.selected.name, ...form })
    reply.send(request, useStream)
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
          stream={{
            checked: useStream,
            onChange: setUseStream,
            disabled: reply.pending,
          }}
        />
        <div className="flex flex-col gap-6">
          <Composer
            system={system}
            onSystemChange={setSystem}
            user={user}
            onUserChange={setUser}
            blocker={blocker}
            pending={reply.pending}
            onSend={send}
            onStop={reply.streaming ? reply.stream.stop : undefined}
          />
          {reply.streamed ? (
            <StreamingResponse
              stream={reply.stream}
              request={reply.streamed}
              onRetry={reply.retryStream}
              onChangeKey={changeKey}
            />
          ) : (
            <ResponsePanel chat={reply.chat} onChangeKey={changeKey} />
          )}
        </div>
      </div>
    </>
  )
}
