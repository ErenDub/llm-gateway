import { formatTokens } from '@/lib/format'
import { EstimatedBadge } from '@/ui/EstimatedBadge'

interface TokenCountProps {
  count: number
  estimated: boolean
}

export function TokenCount({ count, estimated }: TokenCountProps) {
  return (
    <>
      {formatTokens(count, estimated)}
      {estimated && (
        <>
          {' '}
          <EstimatedBadge />
        </>
      )}
    </>
  )
}
