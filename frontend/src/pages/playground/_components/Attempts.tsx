import { Badge } from '@/ui/primitives/badge'

export function Attempts({ count, succeeded }: { count: number; succeeded: boolean }) {
  const failures = count - 1
  const plural = failures === 1 ? 'failure' : 'failures'
  return (
    <p className="flex flex-wrap items-center gap-2">
      <span>
        {count} {count === 1 ? 'attempt' : 'attempts'}
      </span>
      {count > 1 && (
        <Badge
          variant="outline"
          className="border-amber-500 bg-amber-500/10 text-amber-700 dark:text-amber-400"
        >
          {succeeded ? `fell back after ${failures} ${plural}` : 'none succeeded'}
        </Badge>
      )}
    </p>
  )
}
