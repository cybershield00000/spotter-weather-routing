import { useEffect, useState, type Ref } from 'react'
import type { PlaceInputValue, PlanRequest } from '../types/api'
import { defaultTimezone, timezoneOptions } from '../utils/format'
import type { PlaceTarget, TripPlaces } from '../utils/locations'
import PlaceInput from './PlaceInput'

interface TripFormProps {
  loading: boolean
  serverFieldErrors?: Record<string, string>
  onSubmit: (request: PlanRequest) => void
  // F12: reports the form's current inputs on every change so the App
  // can tell whether a displayed result still matches them.
  onInputsChange?: (request: PlanRequest) => void
  places: TripPlaces
  onPlaceChange: (target: PlaceTarget, text: string, resolved: PlaceInputValue) => void
  onChooseLocation: (target: PlaceTarget, useDevice?: boolean) => void
  pickingTarget: PlaceTarget | null
  placeActionRefs: Record<PlaceTarget, Ref<HTMLButtonElement>>
}

function todayPlusOneHour(): { date: string; time: string } {
  const now = new Date(Date.now() + 60 * 60 * 1000)
  const pad = (n: number) => String(n).padStart(2, '0')
  return {
    date: `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`,
    time: `${pad(now.getHours())}:${pad(now.getMinutes())}`,
  }
}

export default function TripForm({
  loading,
  serverFieldErrors,
  onSubmit,
  onInputsChange,
  places,
  onPlaceChange,
  onChooseLocation,
  pickingTarget,
  placeActionRefs,
}: TripFormProps) {
  const initial = todayPlusOneHour()
  const { text: originText, value: originValue } = places.origin
  const { text: destinationText, value: destinationValue } = places.destination
  const [date, setDate] = useState(initial.date)
  const [time, setTime] = useState(initial.time)
  const [timezone, setTimezone] = useState(defaultTimezone())
  const [load, setLoad] = useState('20000')
  const [interval, setInterval] = useState(25)
  const [errors, setErrors] = useState<Record<string, string>>({})

  // F12: keep the App informed of the current (possibly edited)
  // inputs so a previous result can be labeled stale.
  useEffect(() => {
    onInputsChange?.({
      origin: originValue,
      destination: destinationValue,
      departure_at: `${date}T${time}:00`,
      departure_timezone: timezone,
      load_lb: Number(load),
      sampling_interval_miles: interval,
    })
  }, [
    originValue,
    destinationValue,
    date,
    time,
    timezone,
    load,
    interval,
    onInputsChange,
  ])

  function validate(): Record<string, string> {
    const next: Record<string, string> = {}
    if (!originText.trim()) next.origin = 'Enter an origin city or place.'
    if (!destinationText.trim())
      next.destination = 'Enter a destination city or place.'
    if (!date) next.departure_date = 'Choose a departure date.'
    if (!time) next.departure_time = 'Choose a departure time.'
    const loadNumber = Number(load)
    if (!load.trim() || Number.isNaN(loadNumber) || loadNumber <= 0) {
      next.load_lb = 'Load weight must be a number greater than 0 lb.'
    }
    return next
  }

  function handleSubmit(event: React.FormEvent) {
    event.preventDefault()
    const nextErrors = validate()
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) return
    onSubmit({
      origin: originValue,
      destination: destinationValue,
      departure_at: `${date}T${time}:00`,
      departure_timezone: timezone,
      load_lb: Number(load),
      sampling_interval_miles: interval,
    })
  }

  const fieldError = (key: string) => errors[key] ?? serverFieldErrors?.[key]

  return (
    <form className="trip-form" onSubmit={handleSubmit} noValidate>
      <h2>Plan a trip</h2>
      <PlaceInput
        label="Origin"
        placeholder="e.g. Dallas, TX"
        value={originText}
        resolvedValue={originValue}
        mapButtonRef={placeActionRefs.origin}
        error={fieldError('origin')}
        onChange={(text, resolved) => onPlaceChange('origin', text, resolved)}
        onChooseOnMap={() => onChooseLocation('origin')}
        onUseMyLocation={() => onChooseLocation('origin', true)}
        choosing={pickingTarget === 'origin'}
      />
      <PlaceInput
        label="Destination"
        placeholder="e.g. Denver, CO"
        value={destinationText}
        resolvedValue={destinationValue}
        mapButtonRef={placeActionRefs.destination}
        error={fieldError('destination')}
        onChange={(text, resolved) => onPlaceChange('destination', text, resolved)}
        onChooseOnMap={() => onChooseLocation('destination')}
        onUseMyLocation={() => onChooseLocation('destination', true)}
        choosing={pickingTarget === 'destination'}
      />
      <div className="field-row">
        <div className="field">
          <label htmlFor="departure-date">Departure Date</label>
          <input
            id="departure-date"
            type="date"
            dir="ltr"
            value={date}
            aria-invalid={fieldError('departure_date') ? true : undefined}
            onChange={(e) => setDate(e.target.value)}
          />
          {fieldError('departure_date') && (
            <span className="field-error" role="alert">
              {fieldError('departure_date')}
            </span>
          )}
        </div>
        <div className="field">
          <label htmlFor="departure-time">Departure Time</label>
          <input
            id="departure-time"
            type="time"
            dir="ltr"
            value={time}
            aria-invalid={fieldError('departure_time') ? true : undefined}
            onChange={(e) => setTime(e.target.value)}
          />
          {fieldError('departure_time') && (
            <span className="field-error" role="alert">
              {fieldError('departure_time')}
            </span>
          )}
        </div>
      </div>
      <div className="field">
        <label htmlFor="timezone">Time Zone</label>
        <select
          id="timezone"
          value={timezone}
          onChange={(e) => setTimezone(e.target.value)}
        >
          {timezoneOptions().map((tz) => (
            <option key={tz} value={tz}>
              {tz}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="load-weight">Load Weight (lb)</label>
        <input
          id="load-weight"
          type="number"
          inputMode="numeric"
          min="1"
          step="100"
          value={load}
          aria-invalid={fieldError('load_lb') ? true : undefined}
          onChange={(e) => setLoad(e.target.value)}
        />
        {fieldError('load_lb') && (
          <span className="field-error" role="alert">
            {fieldError('load_lb')}
          </span>
        )}
      </div>
      <fieldset className="field">
        <legend>Checkpoint Interval</legend>
        <div className="interval-options">
          {[10, 25, 50].map((value) => (
            <label key={value} className="interval-option">
              <input
                type="radio"
                name="checkpoint-interval"
                value={value}
                checked={interval === value}
                onChange={() => setInterval(value)}
              />
              {value} mi
            </label>
          ))}
        </div>
      </fieldset>
      {pickingTarget && (
        <p id="map-choice-required" className="field-hint">Confirm or cancel your map selection before planning.</p>
      )}
      <button type="submit" className="primary-button" disabled={loading || pickingTarget !== null}
        aria-describedby={pickingTarget ? 'map-choice-required' : undefined}>
        {loading ? 'Planning…' : 'Find Safest Route'}
      </button>
    </form>
  )
}
