import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/client'

import { ErrorState } from './ErrorState'

afterEach(cleanup)

describe('ErrorState', () => {
  it('renders the details of an ApiError and retries', () => {
    const error = new ApiError('Upstream provider error.', {
      status: 502,
      code: 'upstream_error',
      requestId: 'req-123',
    })
    const onRetry = vi.fn()

    render(<ErrorState error={error} onRetry={onRetry} />)

    screen.getByText('Upstream provider error.')
    screen.getByText(/HTTP 502/)
    screen.getByText(/upstream_error/)
    screen.getByText('req-123')

    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(onRetry).toHaveBeenCalledOnce()
  })
})
