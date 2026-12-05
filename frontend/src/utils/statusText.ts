// Observable status wording: the UI reports what it can see
// (connecting, retrying, elapsed seconds, timeout) and never
// speculates about why the service is slow (no hosting-cause
// claims — the app cannot measure them).

export type BackendStatus = 'checking' | 'retrying' | 'ok' | 'down'

export function backendStatusText(status: BackendStatus): string {
  switch (status) {
    case 'checking':
      return 'Backend: connecting…'
    case 'retrying':
      return 'Backend: connecting (retrying)…'
    case 'ok':
      return 'Backend: connected'
    case 'down':
      return 'Backend: unreachable'
  }
}

// After this many seconds the loading line switches to an elapsed
// counter so a slow plan still shows observable progress.
export const LONG_WAIT_HINT_SECONDS = 8

export function planLoadingText(elapsedSeconds: number): string {
  if (elapsedSeconds >= LONG_WAIT_HINT_SECONDS) {
    return `Still calculating (${elapsedSeconds}s)…`
  }
  return 'Calculating routes and weather…'
}

export const PLAN_TIMEOUT_MESSAGE =
  'The request timed out after 2 minutes. Check your connection and try again.'
