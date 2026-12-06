import { useCallback, useEffect, useRef, useState } from 'react'
import {
  coordinateLabel,
  locationErrorMessage,
  normalizeMapCoordinates,
  type Coordinates,
  type PlaceTarget,
} from '../utils/locations'

export const LOCATION_TIMEOUT_MS = 10000

export interface LocationDraft extends Coordinates {
  name: string
  source: 'map' | 'device' | 'existing'
  accuracyMeters?: number
}

export interface LocationPickerState {
  target: PlaceTarget
  draft: LocationDraft | null
  locating: boolean
  error: string
  // Changes only when opening an existing point or receiving a device location.
  // A map click does not recenter the map under the user's pointer.
  focusPoint: Coordinates | null
}

export default function useLocationPicker() {
  const [selection, setSelection] = useState<LocationPickerState | null>(null)
  const selectionRef = useRef<LocationPickerState | null>(null)
  const requestIdRef = useRef(0)
  const timeoutRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)

  const update = useCallback((next: LocationPickerState | null) => {
    selectionRef.current = next
    setSelection(next)
  }, [])

  const invalidateLocation = useCallback(() => {
    requestIdRef.current += 1
    clearTimeout(timeoutRef.current)
    timeoutRef.current = undefined
  }, [])

  useEffect(() => () => invalidateLocation(), [invalidateLocation])

  const close = useCallback(() => {
    invalidateLocation()
    update(null)
  }, [invalidateLocation, update])

  const open = useCallback((target: PlaceTarget, point: (Coordinates & { name?: string }) | null) => {
    invalidateLocation()
    update({
      target,
      draft: point ? {
        ...point,
        name: point.name || `Map point (${coordinateLabel(point)})`,
        source: 'existing',
      } : null,
      locating: false,
      error: '',
      focusPoint: point,
    })
  }, [invalidateLocation, update])

  const choosePoint = useCallback((point: Coordinates) => {
    const current = selectionRef.current
    if (!current) return
    invalidateLocation()
    const normalized = normalizeMapCoordinates(point.lat, point.lon)
    update({
      ...current,
      locating: false,
      error: normalized ? '' : 'Choose a valid point on the map.',
      draft: normalized ? {
        ...normalized,
        name: `Map point (${coordinateLabel(normalized)})`,
        source: 'map',
      } : null,
    })
  }, [invalidateLocation, update])

  const locate = useCallback(() => {
    const current = selectionRef.current
    if (!current) return
    invalidateLocation()
    const requestId = requestIdRef.current
    const target = current.target
    const pending = { ...current, draft: null, locating: true, error: '' }
    update(pending)

    const isCurrent = () => (
      requestId === requestIdRef.current && selectionRef.current?.target === target
    )
    const fail = (message: string) => {
      if (!isCurrent()) return
      invalidateLocation()
      update({ ...pending, locating: false, error: message })
    }
    if (typeof navigator === 'undefined' || !navigator.geolocation) {
      fail('Current location is not supported in this browser. Choose a point on the map or search for a place.')
      return
    }
    if (typeof window !== 'undefined' && window.isSecureContext === false) {
      fail('Current location requires a secure HTTPS connection. Choose a point on the map or search for a place.')
      return
    }
    // The browser's timeout may exclude time spent on its permission prompt.
    // This UI deadline also prevents a forgotten prompt from leaving a spinner.
    timeoutRef.current = setTimeout(() => fail(locationErrorMessage(3)), LOCATION_TIMEOUT_MS)
    try {
      navigator.geolocation.getCurrentPosition((position) => {
        if (!isCurrent()) return
        const { latitude, longitude, accuracy } = position.coords
        const point = normalizeMapCoordinates(latitude, longitude)
        if (!point || longitude < -180 || longitude > 180) {
          fail('Your device returned an invalid location. Choose a point on the map or try again.')
          return
        }
        invalidateLocation()
        update({
          ...pending,
          locating: false,
          draft: {
            ...point,
            name: `Current location (${coordinateLabel(point)})`,
            source: 'device',
            accuracyMeters: Number.isFinite(accuracy) && accuracy >= 0 ? accuracy : undefined,
          },
          focusPoint: point,
        })
      }, (error) => fail(locationErrorMessage(error.code)), {
        enableHighAccuracy: false,
        timeout: LOCATION_TIMEOUT_MS,
        maximumAge: 0,
      })
    } catch (error) {
      fail(locationErrorMessage(error instanceof DOMException && error.name === 'SecurityError' ? 1 : 2))
    }
  }, [invalidateLocation, update])

  return { selection, selectionRef, open, close, choosePoint, locate }
}
