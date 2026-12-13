import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { http } from 'msw'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { KeysPage } from '@/pages/KeysPage'
import {
  apiKey,
  CREATED_SECRET,
  errorResponse,
  gateway,
  KEYS_URL,
} from '@/test/handlers'
import { renderWithProviders } from '@/test/render'
import { overrideHandlers } from '@/test/server'

const writeText = vi.fn<(text: string) => Promise<void>>()

beforeEach(() => {
  writeText.mockReset().mockResolvedValue()
  Object.defineProperty(navigator, 'clipboard', {
    configurable: true,
    value: { writeText },
  })
})

afterEach(() => {
  Reflect.deleteProperty(navigator, 'clipboard')
})

function click(name: string): void {
  fireEvent.click(screen.getByRole('button', { name }))
}

async function submitName(name: string): Promise<void> {
  // The header button; an empty list shows a second one.
  const [createButton] = await screen.findAllByRole('button', {
    name: 'Create key',
  })
  fireEvent.click(createButton)
  fireEvent.change(screen.getByLabelText('Name'), { target: { value: name } })
  click('Create')
}

/** Neither in the markup nor as the value of a field. */
function expectNoSecret(): void {
  expect(document.body.innerHTML).not.toContain(CREATED_SECRET)
  expect(screen.queryByDisplayValue(CREATED_SECRET)).toBeNull()
}

describe('KeysPage list', () => {
  it('shows skeletons, then the keys', async () => {
    gateway.keys = [apiKey()]
    renderWithProviders(<KeysPage />)

    const loading = screen.getByRole('status')
    expect(loading.querySelector('[data-slot="skeleton"]')).not.toBeNull()

    const row = await screen.findByRole('row', { name: /billing-service/ })
    expect(within(row).getByText('gw_abc123def…')).toBeTruthy()
    expect(within(row).getByText('Active')).toBeTruthy()
    expect(within(row).getByText('Never')).toBeTruthy()
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('offers to create a key when there are none', async () => {
    renderWithProviders(<KeysPage />)

    const title = await screen.findByText('No API keys yet')
    const emptyState = within(title.parentElement!)
    fireEvent.click(emptyState.getByRole('button', { name: 'Create key' }))
    expect(screen.getByRole('dialog', { name: 'Create key' })).toBeTruthy()
  })

  it('shows the error and refetches on Try again', async () => {
    gateway.keys = [apiKey()]
    overrideHandlers(
      http.get(KEYS_URL, () => errorResponse(500, 'The database is down.'), {
        once: true,
      }),
    )
    renderWithProviders(<KeysPage />)

    expect(await screen.findByText('The database is down.')).toBeTruthy()
    click('Try again')
    expect(await screen.findByText('billing-service')).toBeTruthy()
  })
})

describe('KeysPage create', () => {
  it('shows the secret once, then forgets it and refetches', async () => {
    renderWithProviders(<KeysPage />)
    await submitName('reporting')

    await screen.findByRole('dialog', { name: 'Your new API key' })
    expect(screen.getByDisplayValue(CREATED_SECRET)).toBeTruthy()
    click('Copy')
    expect(await screen.findByRole('button', { name: 'Copied ✓' })).toBeTruthy()
    expect(writeText).toHaveBeenCalledExactlyOnceWith(CREATED_SECRET)

    click('Done')
    expect(screen.queryByRole('dialog')).toBeNull()
    expectNoSecret()
    expect(await screen.findByRole('row', { name: /reporting/ })).toBeTruthy()
    expect(gateway.listRequests).toBe(2)
    expectNoSecret()
  })

  it('shows a rejected name under the field', async () => {
    overrideHandlers(
      http.post(KEYS_URL, () =>
        errorResponse(400, 'name: That name is taken.', 'name'),
      ),
    )
    renderWithProviders(<KeysPage />)
    await submitName('reporting')

    const message = await screen.findByText('name: That name is taken.')
    const field = screen.getByLabelText('Name')
    expect(field.getAttribute('aria-invalid')).toBe('true')
    expect(field.getAttribute('aria-describedby')).toBe(message.id)
    expect(field.parentElement!.lastElementChild).toBe(message)
  })

  it('asks before closing an uncopied secret', async () => {
    renderWithProviders(<KeysPage />)
    await submitName('reporting')
    await screen.findByRole('dialog', { name: 'Your new API key' })

    click('Close')
    expect(
      screen.getByRole('alertdialog', { name: 'Close without copying?' }),
    ).toBeTruthy()
    click('Cancel')
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull())
    expect(screen.getByDisplayValue(CREATED_SECRET)).toBeTruthy()

    click('Close')
    click('Close anyway')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expectNoSecret()
  })
})

describe('KeysPage revoke', () => {
  it('deletes the confirmed key and shows its row as revoked', async () => {
    const other = apiKey({
      id: '00000000-0000-4000-8000-000000000002',
      name: 'other-service',
    })
    gateway.keys = [apiKey(), other]
    renderWithProviders(<KeysPage />)
    await screen.findByText('other-service')

    click('Revoke other-service')
    expect(gateway.revokedIds).toEqual([])
    click('Revoke')

    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull())
    expect(gateway.revokedIds).toEqual([other.id])
    const row = screen.getByRole('row', { name: /other-service/ })
    expect(within(row).getByText('Revoked')).toBeTruthy()
    expect(within(row).queryByRole('button')).toBeNull()
  })
})
