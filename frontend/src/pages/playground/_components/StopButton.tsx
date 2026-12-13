import { SquareIcon } from 'lucide-react'
import { useEffect } from 'react'

import { Button } from '@/ui/primitives/button'

/** Mounted only while a stream is in flight, so Escape works only then. */
export function StopButton({ onStop }: { onStop: () => void }) {
  useEffect(() => {
    // On the window: focus is lost when this button replaces Send.
    function handleKeyDown(event: KeyboardEvent): void {
      // Already handled, e.g. Escape closing an open list.
      if (event.key !== 'Escape' || event.defaultPrevented) return
      if (!event.isComposing) onStop()
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [onStop])

  return (
    <Button type="button" variant="outline" onClick={onStop}>
      <SquareIcon aria-hidden />
      Stop
    </Button>
  )
}
