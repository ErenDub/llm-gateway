import type { RequestDetail } from '@/api/client'
import { formatCost, formatMs, formatTokens } from '@/lib/format'
import { Stat } from '@/ui/Stat'

/** The vendor of the deployment that served, from its "vendor/model" ID. */
function servingVendor({ final_deployment, attempts }: RequestDetail) {
  const served = attempts.findLast(
    (attempt) => attempt.deployment === final_deployment,
  )
  return served?.model_id.split('/')[0]
}

const yesNo = (value: boolean) => (value ? 'Yes' : 'No')

export function RequestFacts({ request }: { request: RequestDetail }) {
  const { api_key, stream } = request

  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      <Stat term="Key">
        {api_key.name} · {api_key.prefix}
      </Stat>
      <Stat term="Served by">{request.final_deployment ?? '—'}</Stat>
      <Stat term="Vendor">{servingVendor(request) ?? '—'}</Stat>
      <Stat term="Provider">{request.provider ?? '—'}</Stat>
      <Stat term="Stream">{yesNo(stream)}</Stat>
      <Stat term="Cancelled">{yesNo(request.cancelled)}</Stat>
      <Stat term="Input tokens">{formatTokens(request.input_tokens)}</Stat>
      <Stat term="Output tokens">{formatTokens(request.output_tokens)}</Stat>
      <Stat term="Cost">{formatCost(request.cost)}</Stat>
      <Stat term="Latency">{formatMs(request.latency_ms)}</Stat>
      {stream && (
        <Stat term="Time to first token">{formatMs(request.ttft_ms)}</Stat>
      )}
    </dl>
  )
}
