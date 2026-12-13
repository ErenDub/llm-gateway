import { useState } from 'react'

import { PageHeader } from '@/components/PageHeader'
import { CreateKeyButton } from '@/features/keys/CreateKeyButton'
import { CreateKeyDialog } from '@/features/keys/CreateKeyDialog'
import { KeysList } from '@/features/keys/KeysList'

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
