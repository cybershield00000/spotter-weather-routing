import { useEffect, useRef } from 'react'
import L from 'leaflet'
import { useMap } from 'react-leaflet'
import type { ForecastPoint } from '../types/api'

export type HeatmapMetric = 'risk' | 'wind' | 'rain' | 'snow'

/**
 * Weather heatmap (task 069): a custom canvas Leaflet layer fed ONLY by
 * the real forecast points from the API response (forecast_frames).
 *
 * Choice: custom canvas layer instead of the leaflet.heat plugin —
 * same rendering idea (radial-gradient blobs per point), no extra
 * dependency, full control over redraw timing for task 074.
 *
 * Intensity is normalized against the official risk thresholds:
 * wind 55 mph, rain 1.0 in/hr, snow 3.0 in/hr, risk score 4 (No Travel).
 * F11: Unknown points (no forecast for the displayed hour) are drawn
 * as distinct gray ringed markers, never skipped — previously both
 * Unknown and Low (intensity 0) rendered as nothing, so missing data
 * looked exactly like calm weather. Low now draws at the low end of
 * the color scale. The visual blend between points is an estimate
 * limited to the trip corridors where checkpoints exist; it is not a
 * full-area forecast.
 */
function intensity(point: ForecastPoint, metric: HeatmapMetric): number | null {
  if (metric === 'risk') {
    return point.risk.score === null ? null : point.risk.score / 4
  }
  if (!point.weather) return null
  switch (metric) {
    case 'wind':
      return Math.min(point.weather.wind_mph / 55, 1)
    case 'rain':
      return Math.min(point.weather.rain_in_hr / 1.0, 1)
    case 'snow':
      return Math.min(point.weather.snow_in_hr / 3.0, 1)
  }
}

// Blue -> green -> yellow -> orange -> red, matching the legend gradient.
function colorFor(value: number): string {
  const stops: [number, [number, number, number]][] = [
    [0, [37, 99, 235]],
    [0.25, [22, 163, 74]],
    [0.5, [234, 179, 8]],
    [0.75, [249, 115, 22]],
    [1, [220, 38, 38]],
  ]
  for (let i = 1; i < stops.length; i++) {
    if (value <= stops[i][0]) {
      const [v1, c1] = stops[i - 1]
      const [v2, c2] = stops[i]
      const t = (value - v1) / (v2 - v1 || 1)
      const rgb = c1.map((c, j) => Math.round(c + (c2[j] - c) * t))
      return `rgb(${rgb[0]},${rgb[1]},${rgb[2]})`
    }
  }
  return 'rgb(220,38,38)'
}

class HeatmapCanvasLayer extends L.Layer {
  private canvas: HTMLCanvasElement | null = null
  private points: ForecastPoint[] = []
  private metric: HeatmapMetric = 'risk'

  setData(points: ForecastPoint[], metric: HeatmapMetric) {
    this.points = points
    this.metric = metric
    this.draw()
  }

  onAdd(map: L.Map): this {
    const pane = map.getPanes().overlayPane
    this.canvas = L.DomUtil.create('canvas', 'heatmap-canvas', pane)
    this.canvas.style.pointerEvents = 'none'
    map.on('moveend zoomend resize', this.draw, this)
    this.draw()
    return this
  }

  onRemove(map: L.Map): this {
    map.off('moveend zoomend resize', this.draw, this)
    this.canvas?.remove()
    this.canvas = null
    return this
  }

  private draw = () => {
    const map = this._map
    if (!map || !this.canvas) return
    const size = map.getSize()
    const topLeft = map.containerPointToLayerPoint([0, 0])
    L.DomUtil.setPosition(this.canvas, topLeft)
    this.canvas.width = size.x
    this.canvas.height = size.y
    const ctx = this.canvas.getContext('2d')
    if (!ctx) return
    ctx.clearRect(0, 0, size.x, size.y)
    const radius = 46
    for (const point of this.points) {
      const value = intensity(point, this.metric)
      const pixel = map.latLngToContainerPoint([point.lat, point.lon])
      if (
        pixel.x < -radius || pixel.y < -radius ||
        pixel.x > size.x + radius || pixel.y > size.y + radius
      ) {
        continue
      }
      if (value === null) {
        // F11: Unknown — gray disc with a ring and "?" so missing
        // forecast data can never be mistaken for Low risk.
        ctx.beginPath()
        ctx.arc(pixel.x, pixel.y, 12, 0, Math.PI * 2)
        ctx.fillStyle = 'rgba(107, 114, 128, 0.45)'
        ctx.fill()
        ctx.lineWidth = 2
        ctx.strokeStyle = 'rgba(55, 65, 81, 0.9)'
        ctx.stroke()
        ctx.fillStyle = '#111827'
        ctx.font = 'bold 13px sans-serif'
        ctx.textAlign = 'center'
        ctx.textBaseline = 'middle'
        ctx.fillText('?', pixel.x, pixel.y + 1)
        continue
      }
      // Known values, including 0 (Low / calm), draw at their scale
      // position so a calm corridor is visibly different from no data.
      const gradient = ctx.createRadialGradient(
        pixel.x, pixel.y, 0, pixel.x, pixel.y, radius,
      )
      const color = colorFor(value)
      gradient.addColorStop(0, color.replace('rgb', 'rgba').replace(')', `,${0.35 + value * 0.4})`))
      gradient.addColorStop(1, color.replace('rgb', 'rgba').replace(')', ',0)'))
      ctx.fillStyle = gradient
      ctx.beginPath()
      ctx.arc(pixel.x, pixel.y, radius, 0, Math.PI * 2)
      ctx.fill()
    }
  }
}

interface HeatmapLayerProps {
  points: ForecastPoint[]
  metric: HeatmapMetric
  visible: boolean
}

export default function HeatmapLayer({ points, metric, visible }: HeatmapLayerProps) {
  const map = useMap()
  const layerRef = useRef<HeatmapCanvasLayer | null>(null)

  // Create the layer once; update its data in place (task 074: no map
  // recreation, no full redraw of routes when the slider moves).
  useEffect(() => {
    const layer = new HeatmapCanvasLayer()
    layerRef.current = layer
    return () => {
      layer.remove()
      layerRef.current = null
    }
  }, [map])

  useEffect(() => {
    const layer = layerRef.current
    if (!layer) return
    if (visible) {
      if (!map.hasLayer(layer)) layer.addTo(map)
      layer.setData(points, metric)
    } else if (map.hasLayer(layer)) {
      layer.remove()
    }
  }, [map, points, metric, visible])

  return null
}
