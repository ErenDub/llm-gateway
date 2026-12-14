import { formatTokens } from '@/lib/format'
import { Button } from '@/ui/primitives/button'

interface RequestsPaginationProps {
  /** From the URL; it can be ahead of the rows while a page loads. */
  page: number
  pageSize: number
  /** Position and number of the rows on screen. */
  offset: number
  count: number
  total: number
  onPageChange: (page: number) => void
}

export function RequestsPagination(props: RequestsPaginationProps) {
  const { page, pageSize, offset, count, total, onPageChange } = props

  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      {/* formatTokens is the grouped-integer format. */}
      <p className="text-sm text-muted-foreground">
        Showing {formatTokens(offset + 1)}–{formatTokens(offset + count)} of{' '}
        {formatTokens(total)}
      </p>
      <div className="flex gap-2">
        <Button
          variant="outline"
          size="sm"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
        >
          Prev
        </Button>
        <Button
          variant="outline"
          size="sm"
          disabled={page >= Math.ceil(total / pageSize)}
          onClick={() => onPageChange(page + 1)}
        >
          Next
        </Button>
      </div>
    </div>
  )
}
