import { useState } from 'react'

import { PageHeader } from '@/ui/PageHeader'
import { CreateKeyButton } from './_components/CreateKeyButton'
import { CreateKeyDialog } from './_components/CreateKeyDialog'
import { KeysList } from './_components/KeysList'

export function KeysPage() {
  const [creating, setCreating] = useState(false)
  const openCreateDialog = () => setCreating(true)

  return (
    <>
      <PageHeader
        title="API keys"
        description="Create, review and revoke the keys that applications use."
        action={<CreateKeyButton onClick={openCreateDialog} />}
      />
      <KeysList onCreate={openCreateDialog} />
      {creating && <CreateKeyDialog onClose={() => setCreating(false)} />}
    </>
  )
}
