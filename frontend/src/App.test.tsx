import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { renderWithProviders } from '@/test/render'
import { overrideHandlers } from '@/test/server'
import { apiBaseUrl } from '@/config'
import { http, HttpResponse } from 'msw'

import App from './App'

describe('App routes', () => {
  it.each([
    ['/keys', 'API keys'],
    ['/playground', 'Playground'],
    ['/usage', 'Usage'],
  ])('loads %s on demand, inside the layout', async (route, heading) => {
    overrideHandlers(
      http.get(`${apiBaseUrl}/healthz`, () => HttpResponse.json({})),
      http.get(`${apiBaseUrl}/admin/usage`, () => new Promise(() => {})),
    )

    renderWithProviders(<App />, undefined, route)

    // The layout is there at once; the page follows.
    expect(screen.getByRole('navigation', { name: 'Main' })).toBeTruthy()
    expect(screen.getByText('Loading…')).toBeTruthy()
    expect(screen.queryByRole('heading', { name: heading })).toBeNull()
    expect(
      await screen.findByRole('heading', { name: heading }, { timeout: 5000 }),
    ).toBeTruthy()
  })
})
