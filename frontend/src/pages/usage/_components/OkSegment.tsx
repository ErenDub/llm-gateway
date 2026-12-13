import { Rectangle, type BarShapeProps } from 'recharts'

const GAP = 2

/** The lower part of a stacked bar. */
export function OkSegment(props: BarShapeProps) {
  const { y, height, payload } = props
  const hasErrors = (payload as { errors: number }).errors > 0
  // Leave a gap under the errors, without erasing a very short segment.
  const gap = hasErrors ? Math.max(0, Math.min(GAP, height - 1)) : 0

  return (
    <Rectangle
      {...props}
      y={y + gap}
      height={height - gap}
      radius={hasErrors ? 0 : [4, 4, 0, 0]}
    />
  )
}
