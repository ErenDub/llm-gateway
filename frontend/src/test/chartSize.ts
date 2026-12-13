import { vi } from 'vitest'

/**
 * jsdom does no layout. Give every element this size and report it through a
 * ResizeObserver, as a browser would, so Recharts can render. Undo with
 * `vi.unstubAllGlobals()` and `vi.restoreAllMocks()`.
 */
export function stubChartSize(width: number, height = 280): void {
  vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(width)
  vi.spyOn(Element.prototype, 'clientHeight', 'get').mockReturnValue(height)
  vi.stubGlobal(
    'ResizeObserver',
    class {
      notify: () => void
      constructor(callback: () => void) {
        this.notify = callback
      }
      observe() {
        queueMicrotask(this.notify)
      }
      unobserve() {}
      disconnect() {}
    },
  )
}
