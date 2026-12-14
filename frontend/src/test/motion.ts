import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

const FRAME_MS = 16

/** Stubbed animation frames that have not run or been cancelled yet. */
const pending = new Set<ReturnType<typeof setTimeout>>()

// No frame may outlive its test: one that fires after jsdom is torn down fails
// the run. Registered in each test file that imports this helper.
afterEach(() => {
  // Unmounting first, so that nothing asks for a frame after they are cleared.
  cleanup()
  pending.forEach(clearTimeout)
  pending.clear()
  vi.unstubAllGlobals()
})

function requestFrame(frame: FrameRequestCallback) {
  const id = setTimeout(() => {
    pending.delete(id)
    if (typeof window === 'undefined') return
    frame(performance.now())
  }, FRAME_MS)
  pending.add(id)
  return id
}

function cancelFrame(id: ReturnType<typeof setTimeout>) {
  clearTimeout(id)
  pending.delete(id)
}

/**
 * For tests of animation only; elsewhere, render with animations off.
 *
 * jsdom has no `matchMedia`. Answer the reduced motion query, which decides
 * whether charts animate, and give animation frames a clock they can finish on:
 * jsdom's timestamps do not share `performance.now()`'s origin, which Recharts
 * compares them with. Undone after each test.
 */
export function stubReducedMotion(reduce: boolean): void {
  vi.stubGlobal('matchMedia', () => ({
    matches: reduce,
    addEventListener() {},
    removeEventListener() {},
  }))
  vi.stubGlobal('requestAnimationFrame', requestFrame)
  vi.stubGlobal('cancelAnimationFrame', cancelFrame)
}
