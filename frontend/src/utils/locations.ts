import type { PlaceInputValue } from '../types/api'

export type PlaceTarget = 'origin' | 'destination'

export interface Coordinates {
  lat: number
  lon: number
}

export interface TripPlaceInput {
  text: string
  value: PlaceInputValue
}

export type TripPlaces = Record<PlaceTarget, TripPlaceInput>

export function normalizeMapCoordinates(lat: number, lon: number): Coordinates | null {
  if (!Number.isFinite(lat) || !Number.isFinite(lon) || lat < -90 || lat > 90) {
    return null
  }
  // Leaflet allows horizontal world wrapping; the API expects [-180, 180].
  return { lat, lon: lon >= -180 && lon <= 180 ? lon : ((lon + 180) % 360 + 360) % 360 - 180 }
}

export function coordinateLabel(point: Coordinates): string {
  return `${point.lat.toFixed(5)}, ${point.lon.toFixed(5)}`
}

export function placeCoordinates(value: PlaceInputValue): Coordinates | null {
  return typeof value === 'string' ? null : { lat: value.lat, lon: value.lon }
}

export function locationErrorMessage(code: number): string {
  switch (code) {
    case 1:
      return 'Location permission was denied. Allow location in your browser, or choose a point on the map.'
    case 2:
      return 'Your current location is unavailable. Try again or choose a point on the map.'
    case 3:
      return 'Finding your location timed out. Try again or choose a point on the map.'
    default:
      return 'Could not get your current location. Try again or choose a point on the map.'
  }
}
