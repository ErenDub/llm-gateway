import type { ChatRequest } from '@/api/stream'

export type CurlRequest = ChatRequest & { stream?: boolean }

/** Single quotes stop the shell expanding anything inside. */
function quote(text: string): string {
  return `'${text.replaceAll("'", `'\\''`)}'`
}

/** The real key is left out: the shell fills in $KEY. */
export function buildCurl(baseUrl: string, body: CurlRequest): string {
  // -N stops curl buffering, so a stream is printed as it arrives.
  const curl = body.stream ? 'curl -N' : 'curl'
  return [
    `${curl} ${quote(`${baseUrl}/v1/chat/completions`)}`,
    '  -H "Authorization: Bearer $KEY"',
    "  -H 'Content-Type: application/json'",
    `  -d ${quote(JSON.stringify(body))}`,
  ].join(' \\\n')
}
