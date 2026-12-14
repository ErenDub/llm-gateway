import {
  ActivityIcon,
  CoinsIcon,
  HashIcon,
  TriangleAlertIcon,
} from 'lucide-react'

import type { Schema } from '@/api/client'
import {
  formatCost,
  formatPercent,
  formatTokens,
  HIGH_ERROR_RATE,
} from '@/lib/format'

import { StatCard } from './StatCard'

const GRID = 'grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4'

const CARDS = {
  requests: { title: 'Requests', icon: ActivityIcon },
  tokens: { title: 'Tokens', icon: HashIcon },
  cost: { title: 'Cost', icon: CoinsIcon },
  errorRate: { title: 'Error rate', icon: TriangleAlertIcon },
}

interface UsageStatsProps {
  /** Absent while they load. */
  totals?: Schema<'UsageTotals'>
}

export function UsageStats({ totals }: UsageStatsProps) {
  if (!totals) {
    return (
      <div role="status" className={GRID}>
        <span className="sr-only">Loading usage…</span>
        {Object.values(CARDS).map((card) => (
          <StatCard key={card.title} {...card} loading />
        ))}
      </div>
    )
  }

  const { requests, errors, error_rate, input_tokens, output_tokens } = totals
  return (
    <div className={GRID}>
      <StatCard
        {...CARDS.requests}
        value={formatTokens(requests)}
        secondary={`${formatTokens(errors)} ${errors === 1 ? 'error' : 'errors'}`}
      />
      <StatCard
        {...CARDS.tokens}
        value={formatTokens(input_tokens + output_tokens)}
        secondary={`${formatTokens(input_tokens)} in · ${formatTokens(output_tokens)} out`}
      />
      <StatCard
        {...CARDS.cost}
        value={formatCost(totals.cost)}
        secondary="priced by the model catalog"
      />
      <StatCard
        {...CARDS.errorRate}
        value={formatPercent(error_rate)}
        secondary={`${formatTokens(errors)} of ${formatTokens(requests)}`}
        warning={error_rate > HIGH_ERROR_RATE}
      />
    </div>
  )
}
