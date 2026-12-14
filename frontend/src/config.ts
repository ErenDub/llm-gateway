const DEFAULT_API_BASE_URL = 'http://localhost:8000'

/** Empty means same origin: requests go to relative paths. */
export const apiBaseUrl: string =
  import.meta.env.VITE_API_BASE_URL ?? DEFAULT_API_BASE_URL

/** For use outside the page, such as curl, which needs an absolute URL. */
export const absoluteApiBaseUrl: string = apiBaseUrl || window.location.origin

/** The base URL as shown to the user. */
export const apiBaseUrlLabel: string =
  apiBaseUrl || `same origin (${window.location.origin})`
