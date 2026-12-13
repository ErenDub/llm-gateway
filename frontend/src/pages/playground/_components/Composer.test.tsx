import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/ui/primitives/tooltip'

import { Composer } from './Composer'

function renderComposer(blocker: string | null) {
  const onSend = vi.fn()
  render(
    <TooltipProvider>
      <Composer
        system=""
        onSystemChange={vi.fn()}
        user="Hello"
        onUserChange={vi.fn()}
        blocker={blocker}
        pending={false}
        onSend={onSend}
      />
    </TooltipProvider>,
  )
  return onSend
}

function press(init: KeyboardEventInit): void {
  const message = screen.getByLabelText('User message')
  fireEvent.keyDown(message, { key: 'Enter', ...init })
}

describe('Composer', () => {
  it('sends on ⌘+Enter, Ctrl+Enter and the button', () => {
    const onSend = renderComposer(null)

    press({ metaKey: true })
    press({ ctrlKey: true })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))

    expect(onSend).toHaveBeenCalledTimes(3)
  })

  it('leaves a plain Enter and a held key alone', () => {
    const onSend = renderComposer(null)

    press({})
    press({ metaKey: true, repeat: true })

    expect(onSend).not.toHaveBeenCalled()
  })

  it('does not send while blocked', () => {
    const onSend = renderComposer('Choose a model.')

    press({ metaKey: true })

    expect(onSend).not.toHaveBeenCalled()
  })
})
