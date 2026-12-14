import { useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import type { Schema } from '@/api/client'
import { formatDayLabel } from '@/lib/dates'

import type { ChartMetric } from '../_hooks/useMetricParam'
import { ChartLegend } from './ChartLegend'
import { ChartTooltip } from './ChartTooltip'
import { OkSegment } from './OkSegment'

type Bucket = Schema<'UsageBucket'>

/** Up to this many days, every one is labelled. */
const ALL_LABELS_DAYS = 14
/** The narrowest slot an upright "Dec 13" fits in. */
const LABEL_WIDTH = 44
const Y_AXIS_WIDTH = 72
const INITIAL_SIZE = { width: 640, height: 280 }
const OK_COLOR = 'var(--chart-2)'
const ERROR_COLOR = 'var(--destructive)'
const TICK = { fill: 'var(--muted-foreground)', fontSize: 12 }
const LEGEND = [
  { label: 'OK', color: OK_COLOR },
  { label: 'Errors', color: ERROR_COLOR },
]

// Outside the component: a new function each render would restart the animation.
// A float only sets the height; the text comes from the original string.
const costValue = (day: Bucket) => Number(day.cost)
const okValue = (day: Bucket) => day.requests - day.errors
const noValue = () => 0

// Axis ticks are round numbers the chart picks, not amounts from the API.
const costTicks = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  notation: 'compact',
  maximumSignificantDigits: 3,
})
const countTicks = new Intl.NumberFormat('en-US', { notation: 'compact' })

/** Keeps a small non-zero value from disappearing next to large ones. */
const atLeast = (values: number[]) => (_: unknown, index: number) =>
  values[index] > 0 ? 2 : 0

/**
 * The same two bars serve both metrics, so a switch moves them from the old
 * heights to the new ones instead of mounting new bars from nothing.
 */
function bars(series: Bucket[], metric: ChartMetric, animate: boolean) {
  const isCost = metric === 'cost'
  // 'auto' animates unless the user asks for reduced motion.
  const animation: 'auto' | false = animate ? 'auto' : false
  const shared = {
    stackId: 'day',
    maxBarSize: 24,
    isAnimationActive: animation,
    animationDuration: 350,
    // Moves at once after the click; the default curve starts almost still.
    animationEasing: 'ease-out' as const,
  }
  const top: [number, number, number, number] = [4, 4, 0, 0]

  return [
    <Bar
      {...shared}
      key="main"
      dataKey={isCost ? costValue : okValue}
      fill={OK_COLOR}
      radius={top}
      shape={isCost ? undefined : OkSegment}
      minPointSize={isCost ? atLeast(series.map(costValue)) : 0}
    />,
    <Bar
      {...shared}
      key="errors"
      dataKey={isCost ? noValue : 'errors'}
      fill={ERROR_COLOR}
      radius={top}
      minPointSize={isCost ? 0 : atLeast(series.map((day) => day.errors))}
    />,
  ]
}

function summary(series: Bucket[], metric: ChartMetric): string {
  const subject = metric === 'cost' ? 'Cost' : 'Requests'
  const first = series.at(0)
  const last = series.at(-1)
  if (!first || !last) return `${subject} per day`
  return `${subject} per day from ${formatDayLabel(first.bucket)} to ${formatDayLabel(last.bucket)}`
}

interface UsageChartProps {
  /** One bucket per day, in order. */
  series: Bucket[]
  metric: ChartMetric
  /** False draws the bars at once. Otherwise reduced motion still applies. */
  isAnimationActive?: boolean
}

export function UsageChart(props: UsageChartProps) {
  const { series, metric, isAnimationActive = true } = props
  const [width, setWidth] = useState(INITIAL_SIZE.width)
  const everyDay = series.length <= ALL_LABELS_DAYS
  // Every label has to show, so slant them when upright ones would collide.
  const slant =
    everyDay && (width - Y_AXIS_WIDTH) / series.length < LABEL_WIDTH

  return (
    <figure
      aria-label={summary(series, metric)}
      className="flex h-70 flex-col"
    >
      {/* Always laid out, so switching metric does not resize the plot. */}
      <ChartLegend items={LEGEND} hidden={metric !== 'requests'} />
      <div className="min-h-0 flex-1">
        <ResponsiveContainer
          width="100%"
          height="100%"
          initialDimension={INITIAL_SIZE}
          onResize={setWidth}
        >
          <BarChart data={series}>
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis
              dataKey="bucket"
              tickFormatter={(day: string) => formatDayLabel(day)}
              interval={everyDay ? 0 : 'preserveStartEnd'}
              minTickGap={24}
              {...(slant && {
                angle: -45,
                textAnchor: 'end' as const,
                height: 48,
              })}
              tick={TICK}
              tickLine={false}
              stroke="var(--border)"
            />
            <YAxis
              width={Y_AXIS_WIDTH}
              tickFormatter={(value: number) =>
                (metric === 'cost' ? costTicks : countTicks).format(value)
              }
              allowDecimals={metric === 'cost'}
              tick={TICK}
              tickLine={false}
              axisLine={false}
            />
            <Tooltip
              cursor={{ fill: 'var(--muted)', stroke: 'none' }}
              isAnimationActive={false}
              content={(props) => <ChartTooltip {...props} metric={metric} />}
            />
            {bars(series, metric, isAnimationActive)}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </figure>
  )
}
