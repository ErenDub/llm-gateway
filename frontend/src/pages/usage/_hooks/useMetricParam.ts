import { useSearchParams } from 'react-router'

export type ChartMetric = 'cost' | 'requests'

/** The chart metric in `?metric=`; cost if that is missing or unknown. */
export function useMetricParam() {
  const [params, setParams] = useSearchParams()
  const metric: ChartMetric =
    params.get('metric') === 'requests' ? 'requests' : 'cost'

  function setMetric(next: ChartMetric) {
    setParams(
      (current) => {
        const updated = new URLSearchParams(current)
        updated.set('metric', next)
        return updated
      },
      { replace: true },
    )
  }

  return [metric, setMetric] as const
}
