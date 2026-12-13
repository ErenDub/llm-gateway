interface SendRequirements {
  hasKey: boolean
  hasModel: boolean
  validParams: boolean
  userMessage: string
  pending: boolean
}

/** Why the message cannot be sent yet, or null if it can. */
export function sendBlocker(requirements: SendRequirements): string | null {
  if (requirements.pending) return 'Waiting for the response.'
  if (!requirements.hasKey) return 'Add an API key to send.'
  if (!requirements.hasModel) return 'Choose a model.'
  if (!requirements.validParams) return 'Fix the temperature or max tokens.'
  if (!requirements.userMessage.trim()) return 'Write a user message.'
  return null
}
