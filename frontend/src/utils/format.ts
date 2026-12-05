import type { RiskLevel } from '../types/api'

export const RISK_LABELS: Record<RiskLevel, string> = {
  low: 'Low',
  moderate: 'Moderate',
  high: 'High',
  severe: 'Severe',
  no_travel: 'No Travel',
  unknown: 'Unknown',
}

// Semantic risk colors (task 067). Risk is always paired with a text
// label in the UI, never conveyed by color alone (task 073).
export const RISK_COLORS: Record<RiskLevel, string> = {
  low: '#16a34a',
  moderate: '#eab308',
  high: '#f97316',
  severe: '#dc2626',
  no_travel: '#7e22ce',
  unknown: '#6b7280',
}

// Route identity colors (task 066): deliberately distinct from risk colors.
export const ROUTE_COLORS = ['#2563eb', '#0d9488', '#7c3aed', '#b45309']

export function routeColor(index: number): string {
  return ROUTE_COLORS[index % ROUTE_COLORS.length]
}

export function routeLabel(index: number): string {
  return `Route ${String.fromCharCode(65 + index)}`
}

export function formatMiles(miles: number): string {
  return `${miles.toFixed(0)} mi`
}

export function formatDuration(seconds: number): string {
  const totalMinutes = Math.round(seconds / 60)
  const hours = Math.floor(totalMinutes / 60)
  const minutes = totalMinutes % 60
  if (hours === 0) return `${minutes} min`
  return minutes === 0 ? `${hours} h` : `${hours} h ${minutes} min`
}

// Backend returns ISO strings; *_local fields already carry the chosen
// timezone offset, so format them without re-interpreting in browser tz.
export function formatLocalDateTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

export function formatLocalTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleTimeString(undefined, {
    hour: 'numeric',
    minute: '2-digit',
  })
}

export function formatNumber(value: number, digits = 1): string {
  return value.toFixed(digits)
}

export const TIMEZONES = [
  'UTC',
  'America/New_York',
  'America/Chicago',
  'America/Denver',
  'America/Phoenix',
  'America/Los_Angeles',
  'America/Anchorage',
  'Pacific/Honolulu',
]

export function defaultTimezone(): string {
  try {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone
    return tz || 'UTC'
  } catch {
    return 'UTC'
  }
}

export function timezoneOptions(): string[] {
  const browser = defaultTimezone()
  return TIMEZONES.includes(browser) ? TIMEZONES : [browser, ...TIMEZONES]
}
