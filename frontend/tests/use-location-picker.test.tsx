import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import useLocationPicker, { LOCATION_TIMEOUT_MS } from '../src/hooks/useLocationPicker'

const requests: { success: PositionCallback; error: PositionErrorCallback | null; options?: PositionOptions }[] = []
const getCurrentPosition = vi.fn((success: PositionCallback, error: PositionErrorCallback | null, options?: PositionOptions) => {
  requests.push({ success, error, options })
})

function position(latitude: number, longitude: number, accuracy = 12): GeolocationPosition {
  return { coords: { latitude, longitude, accuracy }, timestamp: 0 } as GeolocationPosition
}

beforeEach(() => {
  requests.length = 0
  getCurrentPosition.mockClear()
  Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition } })
  Object.defineProperty(window, 'isSecureContext', { configurable: true, value: true })
})

afterEach(() => {
  vi.useRealTimers()
})

function startLocation() {
  const hook = renderHook(() => useLocationPicker())
  expect(getCurrentPosition).not.toHaveBeenCalled()
  act(() => {
    hook.result.current.open('origin', null)
    hook.result.current.locate()
  })
  return hook
}

describe('explicit one-shot location requests', () => {
  it('requests only on locate and stages finite coordinates with a bounded fresh lookup', () => {
    const { result } = startLocation()
    expect(requests[0].options).toEqual({ enableHighAccuracy: false, timeout: 10000, maximumAge: 0 })
    expect(result.current.selection?.locating).toBe(true)
    act(() => requests[0].success(position(0, -96.797, 18)))
    expect(result.current.selection?.draft).toMatchObject({ lat: 0, lon: -96.797, source: 'device', accuracyMeters: 18 })
    expect(result.current.selection?.locating).toBe(false)
    expect(getCurrentPosition).toHaveBeenCalledTimes(1)
  })

  it.each([
    [1, 'permission was denied'],
    [2, 'location is unavailable'],
    [3, 'location timed out'],
  ])('explains location failure code %s and leaves the choice unconfirmed', (code, message) => {
    const { result } = startLocation()
    act(() => requests[0].error?.({ code } as GeolocationPositionError))
    expect(result.current.selection?.error).toContain(message)
    expect(result.current.selection?.draft).toBeNull()
    expect(result.current.selection?.locating).toBe(false)
  })

  it('reports unsupported browsers without attempting a lookup', () => {
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: undefined })
    const { result } = renderHook(() => useLocationPicker())
    act(() => { result.current.open('origin', null); result.current.locate() })
    expect(result.current.selection?.error).toContain('not supported')
    expect(getCurrentPosition).not.toHaveBeenCalled()
  })

  it('bounds an unanswered permission prompt and ignores its eventual callback', () => {
    vi.useFakeTimers()
    const { result } = startLocation()
    act(() => vi.advanceTimersByTime(LOCATION_TIMEOUT_MS + 1))
    expect(result.current.selection?.error).toContain('timed out')
    act(() => requests[0].success(position(10, 20)))
    expect(result.current.selection?.draft).toBeNull()
    expect(result.current.selection?.error).toContain('timed out')
  })

  it.each(['cancel', 'map', 'target', 'new request', 'unmount'] as const)(
    'ignores an obsolete success/error after %s', (action) => {
      const hook = startLocation()
      act(() => {
        if (action === 'cancel') hook.result.current.close()
        if (action === 'map') hook.result.current.choosePoint({ lat: -10, lon: 181 })
        if (action === 'target') hook.result.current.open('destination', null)
        if (action === 'new request') hook.result.current.locate()
        if (action === 'unmount') hook.unmount()
      })
      const before = hook.result.current.selectionRef.current
      act(() => {
        requests[0].success(position(10, 20))
        requests[0].error?.({ code: 1 } as GeolocationPositionError)
      })
      expect(hook.result.current.selectionRef.current).toBe(before)
      if (action === 'map') expect(before?.draft).toMatchObject({ lat: -10, lon: -179 })
      if (action === 'new request') {
        act(() => requests[1].success(position(30, 40)))
        expect(hook.result.current.selection?.draft).toMatchObject({ lat: 30, lon: 40 })
      }
    },
  )

  it('rejects invalid device coordinates and omits non-finite accuracy', () => {
    const { result } = startLocation()
    act(() => requests[0].success(position(Number.NaN, 20)))
    expect(result.current.selection?.error).toContain('invalid location')
    act(() => result.current.locate())
    act(() => requests[1].success(position(-33.865, 151.209, Number.POSITIVE_INFINITY)))
    expect(result.current.selection?.draft).toMatchObject({ lat: -33.865, lon: 151.209 })
    expect(result.current.selection?.draft?.accuracyMeters).toBeUndefined()
  })
})
