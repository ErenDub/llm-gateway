import { vi } from 'vitest'

/**
 * jsdom has no `matchMedia`. Answer the reduced motion query, which decides
 * whether charts animate, and give animation frames a clock they can finish on:
 * jsdom's timestamps do not share `performance.now()`'s origin, which Recharts
 * compares them with. Undo with `vi.unstubAllGlobals()`.
 */
export function stubReducedMotion(reduce: boolean): void {
  vi.stubGlobal('matchMedia', () => ({
    matches: reduce,
    addEventListener() {},
    removeEventListener() {},
  }))
  vi.stubGlobal('requestAnimationFrame', (frame: FrameRequestCallback) =>
    setTimeout(() => frame(performance.now()), 16),
  )
  vi.stubGlobal('cancelAnimationFrame', (id: number) => clearTimeout(id))
}
