import { useEffect, useState } from 'react'

import { LoadingState } from '@/ui/LoadingState'

export function PendingResponse({ startedAt }: { startedAt: number }) {
  const [seconds, setSeconds] = useState(0)

  useEffect(() => {
    // Read from the clock: timers are throttled in background tabs.
    const tick = () => setSeconds(Math.floor((Date.now() - startedAt) / 1000))
    const timer = setInterval(tick, 250)
    return () => clearInterval(timer)
  }, [startedAt])

  // The count stays outside the status region, so it is not read out each second.
  return (
    <div className="flex flex-col items-center">
      <LoadingState label="Waiting for a response…" />
      <p className="text-sm text-muted-foreground">{seconds} s elapsed</p>
    </div>
  )
}
