import { useRef, useState } from 'react'

import { Sheet, SheetContent } from '@/ui/primitives/sheet'

import { RequestDetailView } from './RequestDetailView'

interface RequestDetailSheetProps {
  /** Null while the sheet is closed. */
  requestId: string | null
  onClose: () => void
}

export function RequestDetailSheet(props: RequestDetailSheetProps) {
  const { requestId, onClose } = props
  // Kept after closing, so the content stays while the sheet slides out.
  const [shownId, setShownId] = useState(requestId)
  if (requestId !== null && requestId !== shownId) setShownId(requestId)
  // There is no trigger element for the sheet to give focus back to.
  const opener = useRef<HTMLElement | null>(null)

  function focusSheet(event: Event) {
    opener.current = document.activeElement as HTMLElement | null
    // Not the first control, which may be a badge that opens its tooltip.
    event.preventDefault()
    ;(event.target as HTMLElement).focus()
  }

  function focusOpener(event: Event) {
    event.preventDefault()
    opener.current?.focus()
  }

  return (
    <Sheet
      open={requestId !== null}
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
    >
      <SheetContent
        className="overflow-y-auto data-[side=right]:w-full data-[side=right]:sm:max-w-2xl"
        onOpenAutoFocus={focusSheet}
        onCloseAutoFocus={focusOpener}
      >
        {shownId !== null && <RequestDetailView requestId={shownId} />}
      </SheetContent>
    </Sheet>
  )
}
