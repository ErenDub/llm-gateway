import { PageHeader } from '@/ui/PageHeader'

import { RequestCount } from './_components/RequestCount'

export function UsagePage() {
  return (
    <>
      <PageHeader
        title="Usage"
        description="Track requests, tokens and cost over time."
      />
      <RequestCount />
    </>
  )
}
