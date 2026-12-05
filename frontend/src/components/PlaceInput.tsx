import { useEffect, useId, useRef, useState } from 'react'
import { fetchGeocode } from '../services/api'
import type { GeocodeCandidate, PlaceInputValue } from '../types/api'

interface PlaceInputProps {
  label: string
  placeholder: string
  value: string
  onChange: (text: string, resolved: PlaceInputValue) => void
  error?: string
}

const DEBOUNCE_MS = 300

/**
 * Origin/destination input with geocode autocomplete (task 064):
 * debounced queries to GET /api/v1/geocode/, previous request aborted,
 * candidates show city/state/country for disambiguation. Free text is
 * still accepted (the backend geocodes place names).
 */
export default function PlaceInput({
  label,
  placeholder,
  value,
  onChange,
  error,
}: PlaceInputProps) {
  const [candidates, setCandidates] = useState<GeocodeCandidate[]>([])
  const [open, setOpen] = useState(false)
  const [searching, setSearching] = useState(false)
  const containerRef = useRef<HTMLDivElement | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const timerRef = useRef<number | null>(null)
  const inputId = useId()
  const listId = useId()
  const errorId = useId()

  useEffect(() => {
    return () => {
      abortRef.current?.abort()
      if (timerRef.current !== null) window.clearTimeout(timerRef.current)
    }
  }, [])

  function handleTextChange(text: string) {
    onChange(text, text)
    if (timerRef.current !== null) window.clearTimeout(timerRef.current)
    abortRef.current?.abort()
    if (text.trim().length < 2) {
      setCandidates([])
      setOpen(false)
      return
    }
    timerRef.current = window.setTimeout(() => {
      const controller = new AbortController()
      abortRef.current = controller
      setSearching(true)
      fetchGeocode(text.trim(), controller.signal)
        .then((result) => {
          setCandidates(result.candidates)
          setOpen(result.candidates.length > 0)
        })
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === 'AbortError') return
          setCandidates([])
          setOpen(false)
        })
        .finally(() => setSearching(false))
    }, DEBOUNCE_MS)
  }

  function handleSelect(candidate: GeocodeCandidate) {
    onChange(candidate.name, { lat: candidate.lat, lon: candidate.lon })
    setCandidates([])
    setOpen(false)
  }

  return (
    <div
      className="field place-field"
      ref={containerRef}
      onBlur={(e) => {
        // Keep the list open while focus stays inside (keyboard users
        // tabbing from the input to a candidate button).
        if (!containerRef.current?.contains(e.relatedTarget as Node)) {
          setOpen(false)
        }
      }}
    >
      <label htmlFor={inputId}>{label}</label>
      <input
        id={inputId}
        type="text"
        value={value}
        placeholder={placeholder}
        autoComplete="off"
        role="combobox"
        aria-expanded={open}
        aria-controls={listId}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorId : undefined}
        onChange={(e) => handleTextChange(e.target.value)}
        onFocus={() => candidates.length > 0 && setOpen(true)}
      />
      {searching && <span className="field-hint">Searching places…</span>}
      {open && candidates.length > 0 && (
        <ul className="place-options" id={listId} role="listbox">
          {candidates.map((c) => (
            <li key={`${c.lat},${c.lon},${c.name}`}>
              <button
                type="button"
                role="option"
                aria-selected="false"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => handleSelect(c)}
              >
                <span className="place-name">{c.name}</span>
                {(c.city || c.state || c.country) && (
                  <span className="place-detail">
                    {[c.city, c.state, c.country].filter(Boolean).join(', ')}
                  </span>
                )}
              </button>
            </li>
          ))}
        </ul>
      )}
      {error && (
        <span className="field-error" id={errorId} role="alert">
          {error}
        </span>
      )}
    </div>
  )
}
