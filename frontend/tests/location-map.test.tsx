// Uses a real Leaflet map in jsdom. Checks event wiring, live container
// attributes and marker coordinates, not rendered tiles or physical touch.
import { act, render, screen } from '@testing-library/react'
import L from 'leaflet'
import { MapContainer, useMap } from 'react-leaflet'
import { useEffect } from 'react'
import { describe, expect, it, vi } from 'vitest'
import LocationSelectionLayer from '../src/map/LocationSelectionLayer'
import type { PlaceTarget } from '../src/utils/locations'

let map: L.Map
function CaptureMap() {
  const currentMap = useMap()
  useEffect(() => { map = currentMap }, [currentMap])
  return null
}

describe('location selection on a real Leaflet map', () => {
  it('updates the live mode class and accessible name; only explicit mode accepts clicks', () => {
    const onChoosePoint = vi.fn()
    const onCenterChange = vi.fn()
    const tree = (target: PlaceTarget | null) => (
      <MapContainer center={[0, 170]} zoom={4} className="route-map">
        <CaptureMap />
        <LocationSelectionLayer chosenPoints={{ origin: null, destination: null }}
          pickingTarget={target} draftPoint={null} focusPoint={null}
          onChoosePoint={onChoosePoint} onCenterChange={onCenterChange} />
      </MapContainer>
    )
    const { rerender } = render(tree(null))
    const container = screen.getByRole('region', { name: 'Interactive route map' })
    expect(container.classList.contains('is-picking-location')).toBe(false)
    act(() => { map.fire('click', { latlng: L.latLng(0, 190) }) })
    expect(onChoosePoint).not.toHaveBeenCalled()

    rerender(tree('origin'))
    expect(container.classList.contains('is-picking-location')).toBe(true)
    expect(container.getAttribute('aria-describedby')).toBe('location-picker-help')
    act(() => { map.fire('click', { latlng: L.latLng(0, 190) }) })
    expect(onChoosePoint).toHaveBeenLastCalledWith({ lat: 0, lon: 190 })
    act(() => { map.setView([10, 190], 4, { animate: false }) })
    expect(onChoosePoint).toHaveBeenCalledTimes(1)
    expect(onCenterChange).toHaveBeenLastCalledWith({ lat: 10, lon: 190 })

    rerender(tree(null))
    expect(container.classList.contains('is-picking-location')).toBe(false)
    expect(container.hasAttribute('aria-describedby')).toBe(false)
    act(() => { map.fire('click', { latlng: L.latLng(1, 191) }) })
    expect(onChoosePoint).toHaveBeenCalledTimes(1)
  })

  it('displays canonical coordinates in the nearest world copy and keeps pins noninteractive', () => {
    const chosenPoints = { origin: { lat: 0, lon: -170 }, destination: null }
    render(
      <MapContainer center={[0, 170]} zoom={4}>
        <CaptureMap />
        <LocationSelectionLayer chosenPoints={chosenPoints} pickingTarget={null}
          draftPoint={null} focusPoint={null} onChoosePoint={() => {}} onCenterChange={() => {}} />
      </MapContainer>,
    )
    const pins: L.Marker[] = []
    map.eachLayer((layer) => { if (layer instanceof L.Marker) pins.push(layer) })
    expect(pins).toHaveLength(1)
    expect(pins[0].getLatLng().lng).toBe(190)
    expect(pins[0].options.interactive).toBe(false)
    expect(pins[0].options.keyboard).toBe(false)
    act(() => { map.setView([0, -170], 4, { animate: false }) })
    expect(pins[0].getLatLng().lng).toBe(-170)
    expect(chosenPoints.origin.lon).toBe(-170)
  })
})
