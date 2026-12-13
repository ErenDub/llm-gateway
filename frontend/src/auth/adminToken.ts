import { useSyncExternalStore } from 'react'

const STORAGE_KEY = 'llm-gateway.adminToken'

type Listener = () => void

const listeners = new Set<Listener>()
// True after the gateway rejected a saved token, so the gate can say why it is back.
let rejected = false

function notify(): void {
  listeners.forEach((listener) => listener())
}

function subscribe(listener: Listener): () => void {
  listeners.add(listener)
  // Fires when another tab changes the token.
  window.addEventListener('storage', listener)
  return () => {
    listeners.delete(listener)
    window.removeEventListener('storage', listener)
  }
}

export function getAdminToken(): string | null {
  return localStorage.getItem(STORAGE_KEY)
}

export function setAdminToken(token: string): void {
  localStorage.setItem(STORAGE_KEY, token)
  rejected = false
  notify()
}

export function clearAdminToken(): void {
  localStorage.removeItem(STORAGE_KEY)
  rejected = false
  notify()
}

/** Clear a saved token that the gateway no longer accepts. */
export function rejectAdminToken(): void {
  localStorage.removeItem(STORAGE_KEY)
  rejected = true
  notify()
}

export function useAdminToken(): string | null {
  return useSyncExternalStore(subscribe, getAdminToken)
}

export function useAdminTokenRejected(): boolean {
  return useSyncExternalStore(subscribe, () => rejected)
}
