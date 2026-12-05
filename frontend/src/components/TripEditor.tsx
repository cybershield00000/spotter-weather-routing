import type { ReactNode } from 'react'
import type { Place, PlanResponse } from '../types/api'
import { formatLocalDateTime } from '../utils/format'

interface TripEditorProps {
  plan: PlanResponse | null
  expanded: boolean
  onToggle: () => void
  children: ReactNode
}

function placeLabel(place: Place): string {
  return place.name || `${place.lat.toFixed(3)}, ${place.lon.toFixed(3)}`
}

export default function TripEditor({ plan, expanded, onToggle, children }: TripEditorProps) {
  return (
    <section className="trip-editor" aria-label="Trip inputs">
      {plan && (
        <div className="trip-summary">
          <div className="trip-summary-header">
            <span className="trip-summary-label">Last planned trip</span>
            <button
              type="button"
              className="trip-edit-button"
              aria-expanded={expanded}
              aria-controls="trip-input-fields"
              onClick={onToggle}
            >
              {expanded ? 'Hide trip inputs' : 'Edit trip'}
            </button>
          </div>
          <p className="trip-summary-route">
            <span>{placeLabel(plan.origin)}</span>
            <span aria-hidden="true"> → </span>
            <span className="sr-only"> to </span>
            <span>{placeLabel(plan.destination)}</span>
          </p>
          <p className="trip-summary-meta">
            {formatLocalDateTime(plan.departure_at_local, plan.departure_timezone)}
            {' · '}{plan.departure_timezone}
            {' · '}{plan.load_lb.toLocaleString()} lb
          </p>
        </div>
      )}
      {/* Hiding keeps entered values and the search state mounted for edits. */}
      <div id="trip-input-fields" hidden={plan !== null && !expanded}>
        {children}
      </div>
    </section>
  )
}
