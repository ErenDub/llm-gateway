import type { LucideIcon } from 'lucide-react'

import {
  Card,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/ui/primitives/card'
import { Skeleton } from '@/ui/primitives/skeleton'

type StatCardProps = { title: string; icon?: LucideIcon } & (
  | { loading: true }
  | {
      loading?: false
      value: string
      secondary: string
      /** Colors the value as something to look at. */
      warning?: boolean
    }
)

export function StatCard(props: StatCardProps) {
  const { title, icon: Icon } = props

  return (
    <Card role="group" aria-label={title}>
      <CardHeader>
        <CardTitle className="text-sm text-muted-foreground">{title}</CardTitle>
        {Icon && (
          <CardAction>
            <Icon aria-hidden className="size-4 text-muted-foreground" />
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="flex flex-col gap-1">
        {props.loading ? (
          <>
            <Skeleton className="h-8 w-28" />
            <Skeleton className="h-5 w-36" />
          </>
        ) : (
          <>
            <p
              className={`text-2xl font-semibold tracking-tight break-words tabular-nums ${
                props.warning ? 'text-amber-700 dark:text-amber-400' : ''
              }`}
            >
              {props.value}
            </p>
            {/* Color alone would not reach screen readers. */}
            {props.warning && <span className="sr-only">High</span>}
            <p className="text-muted-foreground">{props.secondary}</p>
          </>
        )}
      </CardContent>
    </Card>
  )
}
