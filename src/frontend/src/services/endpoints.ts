type BrowserLocation = Pick<Location | URL, 'protocol' | 'hostname'>

function trimTrailingSlash(value: string): string {
  return value.replace(/\/+$/, '')
}

function currentLocation(): BrowserLocation {
  if (typeof window !== 'undefined' && window.location) {
    return window.location
  }

  return new URL('http://localhost:3000')
}

export function getApiBaseUrl(
  explicitBaseUrl?: string,
  location: BrowserLocation = currentLocation()
): string {
  if (explicitBaseUrl?.trim()) {
    return trimTrailingSlash(explicitBaseUrl.trim())
  }

  const protocol = location.protocol === 'https:' ? 'https:' : 'http:'
  const hostname = location.hostname || 'localhost'
  return `${protocol}//${hostname}:8089`
}

export function getWebSocketBaseUrl(
  explicitApiBaseUrl?: string,
  location: BrowserLocation = currentLocation()
): string {
  const apiBaseUrl = getApiBaseUrl(explicitApiBaseUrl, location)
  return apiBaseUrl
    .replace(/^https:/, 'wss:')
    .replace(/^http:/, 'ws:')
}
