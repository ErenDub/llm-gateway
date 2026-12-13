import { Loader2Icon } from 'lucide-react'

import { Skeleton } from '@/components/ui/skeleton'

type LoadingStateProps = { label?: string } & (
  | { variant?: 'page' | 'inline' }
  | { variant: 'table'; rows?: number }
)

function Spinner({ className }: { className: string }) {
  return <Loader2Icon className={`animate-spin ${className}`} aria-hidden />
}

/** Without a label, screen readers still hear "Loading…". */
export function LoadingState(props: LoadingStateProps) {
  const { label } = props
  const hiddenLabel = <span className="sr-only">Loading…</span>

  if (props.variant === 'table') {
    return (
      <div role="status" className="flex flex-col gap-2">
        {label ? <span className="text-sm">{label}</span> : hiddenLabel}
        {Array.from({ length: props.rows ?? 5 }, (_, row) => (
          <Skeleton key={row} className="h-9 w-full" />
        ))}
      </div>
    )
  }

  const inline = props.variant === 'inline'
  return (
    <div
      role="status"
      className={
        inline
          ? 'inline-flex items-center gap-2 text-sm text-muted-foreground'
          : 'flex flex-col items-center gap-3 py-16 text-muted-foreground'
      }
    >
      <Spinner className={inline ? 'size-4' : 'size-8'} />
      {label ? <span>{label}</span> : hiddenLabel}
    </div>
  )
}
