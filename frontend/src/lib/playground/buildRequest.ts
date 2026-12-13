import type { ChatCompletionInput } from '@/api/queries'

interface PlaygroundForm {
  model: string
  system: string
  user: string
  temperature: string
  maxTokens: string
}

export function buildRequest(form: PlaygroundForm): ChatCompletionInput {
  const user = { role: 'user' as const, content: form.user }
  const system = { role: 'system' as const, content: form.system }
  return {
    model: form.model,
    messages: form.system.trim() ? [system, user] : [user],
    temperature: Number(form.temperature),
    max_tokens: Number(form.maxTokens),
    stream: false,
  }
}
