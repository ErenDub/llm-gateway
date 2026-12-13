const STORAGE_KEY = 'llm-gateway.playgroundKey'

/** Kept in sessionStorage, so the plain key is gone when the tab closes. */
export function savePlaygroundKey(key: string): void {
  sessionStorage.setItem(STORAGE_KEY, key)
}

/** Forget the saved key if it is the one shown with this display prefix. */
export function clearPlaygroundKey(prefix: string): void {
  if (sessionStorage.getItem(STORAGE_KEY)?.startsWith(prefix)) {
    sessionStorage.removeItem(STORAGE_KEY)
  }
}
