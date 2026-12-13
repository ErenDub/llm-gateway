import type { UsageRecord } from '@/lib/playground/usageRecord'

interface ServedByProps {
  deployment: string | null
  record: UsageRecord
  succeeded: boolean
}

export function ServedBy({ deployment, record, succeeded }: ServedByProps) {
  const served = deployment ?? record?.final_deployment
  if (!served) {
    return succeeded ? null : <p>No deployment served this request</p>
  }
  const attempt = record?.attempts.findLast((a) => a.deployment === served)
  return (
    <div>
      <p>
        Served by <strong>{served}</strong>
      </p>
      {attempt && (
        <p className="text-muted-foreground">
          {attempt.model_id.split('/')[0]} via {attempt.provider}
        </p>
      )}
    </div>
  )
}
