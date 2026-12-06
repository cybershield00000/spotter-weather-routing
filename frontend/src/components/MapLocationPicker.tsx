import type { Ref } from 'react'
import type { LocationPickerState } from '../hooks/useLocationPicker'
import { coordinateLabel, type PlaceTarget } from '../utils/locations'

interface MapLocationPickerProps {
  selection: LocationPickerState
  headingRef: Ref<HTMLHeadingElement>
  onTargetChange: (target: PlaceTarget) => void
  onUseCenter: () => void
  onLocate: () => void
  onConfirm: () => void
  onCancel: () => void
}

export default function MapLocationPicker({
  selection,
  headingRef,
  onTargetChange,
  onUseCenter,
  onLocate,
  onConfirm,
  onCancel,
}: MapLocationPickerProps) {
  const { target, draft, locating, error } = selection
  return (
    <section className="map-location-picker" aria-labelledby="location-picker-title">
      <div className="map-picker-header">
        <h2 id="location-picker-title" tabIndex={-1} ref={headingRef}>Choose {target}</h2>
        <div className="map-picker-targets" role="group" aria-label="Location to choose">
          {(['origin', 'destination'] as const).map((item) => (
            <button key={item} type="button" aria-pressed={target === item} onClick={() => onTargetChange(item)}>
              {item === 'origin' ? 'Origin' : 'Destination'}
            </button>
          ))}
        </div>
      </div>
      <p id="location-picker-help">
        Tap or click the map to place a pin, then confirm. Keyboard: focus the map,
        pan with the arrow keys, then choose Use map center. Escape cancels.
      </p>
      <div className="map-picker-status" role="status" aria-live="polite">
        {locating ? 'Finding your location… You can still choose a point on the map.' : draft ? (
          <>
            <strong>{target === 'origin' ? 'Origin' : 'Destination'} pin:</strong>{' '}
            <span dir="ltr">{coordinateLabel(draft)}</span>
            {draft.source === 'device' && (
              <span> · Device location{draft.accuracyMeters !== undefined
                ? `, accuracy about ${Math.max(1, Math.round(draft.accuracyMeters)).toLocaleString()} m`
                : ', accuracy unavailable'}</span>
            )}
            <span> · Not saved until you confirm.</span>
          </>
        ) : 'No point selected. Tap the map or use your current location.'}
      </div>
      {error && <p className="field-error" role="alert">{error}</p>}
      <div className="map-picker-actions">
        <button type="button" className="secondary-button" onClick={onUseCenter}>Use map center</button>
        <button type="button" className="secondary-button" onClick={onLocate} disabled={locating}>
          {locating ? 'Locating…' : 'Use my location'}
        </button>
        <button type="button" className="primary-button" onClick={onConfirm} disabled={!draft || locating}>
          Confirm {target}
        </button>
        <button type="button" className="secondary-button" onClick={onCancel}>Cancel</button>
      </div>
    </section>
  )
}
