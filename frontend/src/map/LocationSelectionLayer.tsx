import { useEffect, useMemo, useState } from 'react'
import L from 'leaflet'
import { Marker, Tooltip, useMap, useMapEvents } from 'react-leaflet'
import type { Coordinates, PlaceTarget } from '../utils/locations'

export interface LocationSelectionLayerProps {
  chosenPoints: Record<PlaceTarget, Coordinates | null>
  pickingTarget: PlaceTarget | null
  draftPoint: Coordinates | null
  focusPoint: Coordinates | null
  onChoosePoint: (point: Coordinates) => void
  onCenterChange: (point: Coordinates) => void
}

export default function LocationSelectionLayer({
  chosenPoints,
  pickingTarget,
  draftPoint,
  focusPoint,
  onChoosePoint,
  onCenterChange,
}: LocationSelectionLayerProps) {
  const map = useMap()
  const [centerLongitude, setCenterLongitude] = useState(() => map.getCenter().lng)
  useMapEvents({
    click(event) {
      if (!pickingTarget) return
      map.closePopup()
      onChoosePoint({ lat: event.latlng.lat, lon: event.latlng.lng })
    },
    moveend() {
      const point = map.getCenter()
      setCenterLongitude(point.lng)
      onCenterChange({ lat: point.lat, lon: point.lng })
    },
  })

  useEffect(() => {
    const point = map.getCenter()
    onCenterChange({ lat: point.lat, lon: point.lng })
  }, [map, onCenterChange])

  useEffect(() => {
    const container = map.getContainer()
    // MapContainer keeps its initial className; update Leaflet's live element.
    container.classList.toggle('is-picking-location', pickingTarget !== null)
    container.setAttribute('role', 'region')
    container.setAttribute('aria-label', 'Interactive route map')
    if (pickingTarget) {
      map.closePopup()
      container.setAttribute('aria-describedby', 'location-picker-help')
    } else {
      container.removeAttribute('aria-describedby')
    }
    return () => {
      container.removeAttribute('aria-describedby')
      container.classList.remove('is-picking-location')
      container.removeAttribute('role')
      container.removeAttribute('aria-label')
    }
  }, [map, pickingTarget])

  useEffect(() => {
    if (!focusPoint) return
    map.setView([focusPoint.lat, focusPoint.lon], Math.max(map.getZoom(), 12), { animate: false })
  }, [map, focusPoint])

  const icons = useMemo(() => ({
    origin: L.divIcon({
      className: 'place-map-pin origin-pin',
      html: '<span aria-hidden="true">O</span>',
      iconSize: [30, 38],
      iconAnchor: [15, 38],
      tooltipAnchor: [0, -35],
    }),
    destination: L.divIcon({
      className: 'place-map-pin destination-pin',
      html: '<span aria-hidden="true">D</span>',
      iconSize: [30, 38],
      iconAnchor: [15, 38],
      tooltipAnchor: [0, -35],
    }),
  }), [])

  return <>
    {(['origin', 'destination'] as const).map((target) => {
      const isDraft = pickingTarget === target
      const point = isDraft ? draftPoint : chosenPoints[target]
      if (!point) return null
      // Saved coordinates stay canonical, but a visible tile can belong to
      // an adjacent world copy near the date line. Keep the pin on that copy.
      const displayLongitude = point.lon + 360 * Math.round((centerLongitude - point.lon) / 360)
      return (
        <Marker key={target} position={[point.lat, displayLongitude]} icon={icons[target]}
          interactive={false} keyboard={false} zIndexOffset={1000}>
          <Tooltip permanent direction="top" interactive={false} className="place-map-label">
            {target === 'origin' ? 'Origin' : 'Destination'}{isDraft ? ' · not saved' : ''}
          </Tooltip>
        </Marker>
      )
    })}
  </>
}
