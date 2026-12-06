import { useEffect, useId, useRef, useState, type Ref } from 'react'
import { fetchGeocode } from '../services/api'
import type { GeocodeCandidate, PlaceInputValue } from '../types/api'
import { shouldAcceptSearchResult } from '../utils/searchGuard'

interface PlaceInputProps {
  label: string
  placeholder: string
  value: string
  onChange: (text: string, resolved: PlaceInputValue) => void
  error?: string
  resolvedValue?: PlaceInputValue
  mapButtonRef?: Ref<HTMLButtonElement>
  onChooseOnMap?: () => void
  onUseMyLocation?: () => void
  choosing?: boolean
}

/**
 * Origin/destination input with EXPLICIT place search (F07).
 *
 * Nominatim's public usage policy prohibits autocomplete against
 * the public endpoint, so typing never sends a request: a search
 * runs only when the user presses Enter or the Search button.
 * Results support keyboard navigation (ArrowUp/ArrowDown to
 * highlight, Enter to select, Escape to close) and remain
 * tabbable buttons. Stale responses are ignored (request-id
 * check) and a late result never reopens the list after the field
 * loses focus. Free text is still accepted (the backend geocodes
 * place names on submit).
 *
 * F13: blur-outside, selection, and form submit (which moves focus
 * to the submit button, i.e. outside this container) all invalidate
 * any in-flight search — abort + request-id bump — and the response
 * handler additionally requires focus to still be inside the field
 * (utils/searchGuard.ts). A delayed response therefore cannot
 * reopen the suggestion list after the user has moved on.
 *
 * R5: search outcomes are an explicit state machine
 * (idle/searching/results/selected/empty/error) instead of a
 * `searched` boolean. The boolean stayed true after a successful
 * selection (showing "No places found" under a valid place),
 * rendered provider failures as empty results, and Escape closed
 * the menu without invalidating the in-flight request. Escape now
 * invalidates exactly like blur-outside.
 */

type SearchStatus =
  | 'idle'
  | 'searching'
  | 'results'
  | 'selected'
  | 'empty'
  | 'error'
export default function PlaceInput({
  label,
  placeholder,
  value,
  onChange,
  error,
  resolvedValue,
  mapButtonRef,
  onChooseOnMap,
  onUseMyLocation,
  choosing = false,
}: PlaceInputProps) {
  const [candidates, setCandidates] = useState<GeocodeCandidate[]>([])
  const [open, setOpen] = useState(false)
  const [status, setStatus] = useState<SearchStatus>('idle')
  const [highlighted, setHighlighted] = useState(-1)
  const searching = status === 'searching'
  const containerRef = useRef<HTMLDivElement | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const requestIdRef = useRef(0)
  const focusedRef = useRef(false)
  const inputId = useId()
  const listId = useId()
  const errorId = useId()
  const hintId = useId()
  const coordinates = typeof resolvedValue === 'object' ? resolvedValue : null
  const [observedValue, setObservedValue] = useState({ value, resolvedValue })

  // Reset derived search UI before rendering an externally selected map/device
  // value. The input and its focus remain mounted; stale async work is aborted below.
  if (observedValue.value !== value || observedValue.resolvedValue !== resolvedValue) {
    setObservedValue({ value, resolvedValue })
    setCandidates([])
    setOpen(false)
    setHighlighted(-1)
    setStatus(coordinates ? 'selected' : 'idle')
  }

  useEffect(() => {
    // A confirmed map/device point is an external value change. Invalidate
    // both pending requests and settled suggestions for the old text.
    abortRef.current?.abort()
    requestIdRef.current += 1
  }, [value, resolvedValue])

  useEffect(() => {
    return () => {
      abortRef.current?.abort()
      requestIdRef.current += 1
    }
  }, [])

  // F13: invalidate any in-flight search so its (possibly delayed)
  // response can never be accepted afterwards. A search that was
  // in flight returns to idle; a settled outcome (selected/empty/
  // error/results) is left for the caller to overwrite.
  function invalidateSearch() {
    abortRef.current?.abort()
    requestIdRef.current += 1
    setStatus((current) => (current === 'searching' ? 'idle' : current))
  }

  function handleTextChange(text: string) {
    // F07: typing only updates the text — no upstream request, no
    // debounce timer. Any previous results are stale for the new
    // text, so they are cleared and any in-flight search aborted.
    onChange(text, text)
    abortRef.current?.abort()
    requestIdRef.current += 1
    setStatus('idle')
    setCandidates([])
    setOpen(false)
    setHighlighted(-1)
  }

  function runSearch() {
    const query = value.trim()
    if (query.length < 2 || searching || coordinates !== null) return
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    const requestId = requestIdRef.current + 1
    requestIdRef.current = requestId
    setStatus('searching')
    fetchGeocode(query, controller.signal)
      .then((result) => {
        // F13: drop superseded requests and any result that lands
        // after the user left the field — never reopen the list.
        if (
          !shouldAcceptSearchResult({
            requestId,
            currentRequestId: requestIdRef.current,
            focused: focusedRef.current,
          })
        ) {
          return
        }
        setCandidates(result.candidates)
        // R5: an empty success is its own state, distinct from a
        // provider failure and from a completed selection.
        setStatus(result.candidates.length > 0 ? 'results' : 'empty')
        setHighlighted(result.candidates.length > 0 ? 0 : -1)
        setOpen(result.candidates.length > 0)
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return
        if (requestId !== requestIdRef.current) return
        if (!focusedRef.current) return
        // R5: a failed search is an error, not "no places found".
        setCandidates([])
        setOpen(false)
        setStatus('error')
      })
  }

  function handleSelect(candidate: GeocodeCandidate) {
    // F13: selection invalidates any other in-flight search.
    invalidateSearch()
    onChange(candidate.name, {
      lat: candidate.lat,
      lon: candidate.lon,
      name: candidate.name,
    })
    setCandidates([])
    setOpen(false)
    // R5: 'selected' — the empty-result message must not appear
    // beneath a valid chosen place.
    setStatus('selected')
    setHighlighted(-1)
  }

  function handleKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'ArrowDown' && open && candidates.length > 0) {
      event.preventDefault()
      setHighlighted((current) => Math.min(current + 1, candidates.length - 1))
    } else if (event.key === 'ArrowUp' && open && candidates.length > 0) {
      event.preventDefault()
      setHighlighted((current) => Math.max(current - 1, 0))
    } else if (event.key === 'Enter') {
      // Enter searches (or selects the highlighted result); it must
      // not submit the trip form from inside this field.
      event.preventDefault()
      if (open && highlighted >= 0 && candidates[highlighted]) {
        handleSelect(candidates[highlighted])
      } else {
        runSearch()
      }
    } else if (event.key === 'Escape') {
      // R5: Escape invalidates any in-flight search (like blur),
      // so a late response cannot reopen the menu.
      invalidateSearch()
      setOpen(false)
    }
  }

  return (
    <div
      className="field place-field"
      ref={containerRef}
      onFocus={() => {
        focusedRef.current = true
      }}
      onBlur={(e) => {
        // Keep the list open while focus stays inside (keyboard users
        // tabbing from the input to a candidate button). Leaving the
        // container — including clicking the trip form's submit
        // button — invalidates any in-flight search (F13).
        if (!containerRef.current?.contains(e.relatedTarget as Node)) {
          focusedRef.current = false
          invalidateSearch()
          setOpen(false)
        }
      }}
    >
      <label htmlFor={inputId}>{label}</label>
      <div className="place-input-row">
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
          aria-describedby={error ? errorId : hintId}
          onChange={(e) => handleTextChange(e.target.value)}
          onKeyDown={handleKeyDown}
          onFocus={() => candidates.length > 0 && setOpen(true)}
        />
        <button
          type="button"
          className="place-search-button"
          onClick={runSearch}
          disabled={searching || coordinates !== null || value.trim().length < 2}
        >
          {searching ? 'Searching…' : 'Search'}
        </button>
      </div>
      <span className="field-hint" id={hintId}>
        {coordinates ? (
          <span className="selected-coordinates">
            Selected latitude <bdi dir="ltr">{coordinates.lat.toFixed(5)}</bdi>, longitude{' '}
            <bdi dir="ltr">{coordinates.lon.toFixed(5)}</bdi>. Edit the text to search again.
          </span>
        ) : 'Type a place, then press Enter or Search to look it up.'}
      </span>
      {(onChooseOnMap || onUseMyLocation) && (
        <div className="place-location-actions">
          {onChooseOnMap && (
            <button type="button" ref={mapButtonRef} className="secondary-button" aria-label={`Choose ${label.toLowerCase()} on map`}
              aria-pressed={choosing} aria-controls="trip-map" onClick={() => {
                invalidateSearch()
                setCandidates([])
                setOpen(false)
                onChooseOnMap()
              }}>Choose on map</button>
          )}
          {onUseMyLocation && (
            <button type="button" className="secondary-button" aria-label={`Use my location for ${label.toLowerCase()}`}
              aria-controls="trip-map" onClick={() => {
                invalidateSearch()
                setCandidates([])
                setOpen(false)
                onUseMyLocation()
              }}>Use my location</button>
          )}
        </div>
      )}
      {status === 'empty' && (
        <span className="field-hint" role="status">
          No places found for that search.
        </span>
      )}
      {status === 'error' && (
        <span className="field-error" role="alert">
          Place search failed. Please try again.
        </span>
      )}
      {open && candidates.length > 0 && (
        <ul className="place-options" id={listId} role="listbox">
          {candidates.map((c, index) => (
            <li key={`${c.lat},${c.lon},${c.name}`}>
              <button
                type="button"
                role="option"
                aria-selected={index === highlighted}
                className={index === highlighted ? 'highlighted' : undefined}
                onMouseDown={(e) => e.preventDefault()}
                onMouseEnter={() => setHighlighted(index)}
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
