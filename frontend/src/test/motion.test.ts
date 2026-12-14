import { describe, expect, it, vi } from 'vitest'

import { stubReducedMotion } from './motion'

/** Longer than the stubbed frame interval. */
const afterTheFrame = () => new Promise((resolve) => setTimeout(resolve, 50))

describe('stubReducedMotion', () => {
  const leftOver = vi.fn()

  it('leaves a frame pending when a test ends', () => {
    stubReducedMotion(false)

    requestAnimationFrame(leftOver)
  })

  // Runs after the test above: by then its frame must have been dropped.
  it('never runs a frame that outlived its test', async () => {
    await afterTheFrame()

    expect(leftOver).not.toHaveBeenCalled()
  })

  it('does not run a frame once the window is gone', async () => {
    const frame = vi.fn()
    stubReducedMotion(false)
    requestAnimationFrame(frame)
    vi.stubGlobal('window', undefined)

    await afterTheFrame()

    expect(frame).not.toHaveBeenCalled()
  })

  it('does not run a cancelled frame', async () => {
    const frame = vi.fn()
    stubReducedMotion(false)
    cancelAnimationFrame(requestAnimationFrame(frame))

    await afterTheFrame()

    expect(frame).not.toHaveBeenCalled()
  })
})
