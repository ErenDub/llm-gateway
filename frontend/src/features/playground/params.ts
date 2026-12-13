export function temperatureError(value: string): string | null {
  const number = Number(value)
  const inRange = value.trim() !== '' && number >= 0 && number <= 2
  // Compared with a tolerance: 0.7 * 10 is not exactly 7 for every input.
  const onStep = Math.abs(number * 10 - Math.round(number * 10)) < 1e-9
  if (inRange && onStep) return null
  return 'Enter a number from 0 to 2, in steps of 0.1.'
}

export function maxTokensError(value: string): string | null {
  const number = Number(value)
  if (Number.isInteger(number) && number >= 1 && number <= 4096) return null
  return 'Enter a whole number from 1 to 4096.'
}
