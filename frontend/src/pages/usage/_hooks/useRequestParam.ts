import { useSearchParams } from 'react-router'

import { isUuid } from '@/lib/uuid'

/** The request open in `?request=`; null if that is missing or not an ID. */
export function useRequestParam() {
  const [params, setParams] = useSearchParams()
  const text = params.get('request') ?? ''
  const requestId = isUuid(text) ? text : null

  function setRequestId(id: string | null) {
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (id === null) next.delete('request')
        else next.set('request', id)
        return next
      },
      { replace: true },
    )
  }

  return [requestId, setRequestId] as const
}
