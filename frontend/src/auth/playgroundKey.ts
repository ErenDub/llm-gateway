import { useSyncExternalStore } from 'react'

const STORAGE_KEY = 'llm-gateway.playgroundKey'
const MASK_HEAD = 7
const MASK_TAIL = 3

type Listener = () => void

// sessionStorage is per tab, so only changes made through this module matter.
const listeners = new Set<Listener>()

function notify(): void {
  listeners.forEach((listener) => listener())
}

function subscribe(listener: Listener): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

function getPlaygroundKey(): string | null {
  return sessionStorage.getItem(STORAGE_KEY)
}

function removePlaygroundKey(): void {
  sessionStorage.removeItem(STORAGE_KEY)
  notify()
}

/** Kept in sessionStorage, so the plain key is gone when the tab closes. */
export function savePlaygroundKey(key: string): void {
  sessionStorage.setItem(STORAGE_KEY, key)
  notify()
}

/** Forget the saved key if it is the one shown with this display prefix. */
export function clearPlaygroundKey(prefix: string): void {
  if (getPlaygroundKey()?.startsWith(prefix)) removePlaygroundKey()
}

export function usePlaygroundKey(): [
  key: string | null,
  setKey: (key: string) => void,
  clearKey: () => void,
] {
  const key = useSyncExternalStore(subscribe, getPlaygroundKey)
  return [key, savePlaygroundKey, removePlaygroundKey]
}

/** "gw_aB3x…6UI". A key too short to hide anything is masked entirely. */
export function maskKey(key: string): string {
  if (key.length <= MASK_HEAD + MASK_TAIL) return '…'
  return `${key.slice(0, MASK_HEAD)}…${key.slice(-MASK_TAIL)}`
}
