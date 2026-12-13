import { useLayoutEffect, useRef, type UIEvent } from 'react'

/** How close to the bottom still counts as being there, in pixels. */
const BOTTOM_SLACK = 16

interface StreamingOutputProps {
  text: string
  /** The reply is still on its way. */
  active: boolean
}

export function StreamingOutput({ text, active }: StreamingOutputProps) {
  const boxRef = useRef<HTMLDivElement>(null)
  const followRef = useRef(true)

  useLayoutEffect(() => {
    // Each new reply is followed again.
    if (!text) followRef.current = true
    const box = boxRef.current
    if (active && box && followRef.current) box.scrollTop = box.scrollHeight
  }, [text, active])

  function handleScroll(event: UIEvent<HTMLDivElement>): void {
    const { scrollHeight, scrollTop, clientHeight } = event.currentTarget
    followRef.current = scrollHeight - scrollTop - clientHeight <= BOTTOM_SLACK
  }

  return (
    <div
      ref={boxRef}
      onScroll={handleScroll}
      tabIndex={0}
      role="region"
      aria-label="Response text"
      className="max-h-96 overflow-y-auto"
    >
      {active && !text && (
        <p className="text-muted-foreground">Connecting…</p>
      )}
      <p className="break-words whitespace-pre-wrap">
        {text}
        {active && (
          <span
            aria-hidden
            data-slot="caret"
            className="ml-0.5 inline-block h-4 w-2 animate-pulse bg-foreground align-text-bottom"
          />
        )}
      </p>
    </div>
  )
}
