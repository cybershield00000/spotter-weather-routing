// F12: bind a plan result to the inputs that produced it.
//
// The App keeps a snapshot of the submitted PlanRequest. Whenever the
// form's current inputs no longer match that snapshot, the displayed
// result is stale and must be labeled "Previous result — not
// recalculated for current inputs" instead of silently appearing to
// belong to the edited inputs. This module is pure (no React) so the
// staleness predicate can be unit-tested with plain Node
// (frontend/tests/stale-plan.test.mjs).

export interface PlanInputsLike {
  origin: string | { lat: number; lon: number }
  destination: string | { lat: number; lon: number }
  departure_at: string
  departure_timezone?: string
  load_lb: number
  sampling_interval_miles: number
}

function placeKey(place: PlanInputsLike['origin']): string {
  return typeof place === 'string'
    ? `name:${place.trim().toLowerCase()}`
    : `coord:${place.lat},${place.lon}`
}

/** Stable key for a set of trip inputs; equal keys = same trip. */
export function planInputsKey(inputs: PlanInputsLike): string {
  return [
    placeKey(inputs.origin),
    placeKey(inputs.destination),
    inputs.departure_at,
    inputs.departure_timezone ?? '',
    String(inputs.load_lb),
    String(inputs.sampling_interval_miles),
  ].join('|')
}

/**
 * True when a result computed for `submitted` inputs is being shown
 * while the form now holds different `current` inputs. Missing
 * snapshots are not stale (nothing to compare against yet).
 */
export function isPlanStale(
  submitted: PlanInputsLike | null,
  current: PlanInputsLike | null,
): boolean {
  if (!submitted || !current) return false
  return planInputsKey(submitted) !== planInputsKey(current)
}
