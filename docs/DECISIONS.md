# Engineering Decisions — RouteShield

Each decision: problem, options, chosen approach, reason.

## D1. Threshold boundary interpretation
- Problem: Spotter's table ranges overlap at boundaries (e.g. rain 0.10
  appears in both Low "<0.10" and Moderate "0.10–0.25").
- Decision: lower bound inclusive, upper bound exclusive, except the
  top of Severe which is inclusive before No Travel:
  - Wind: <25 Low; 25–<35 Moderate; 35–<45 High; 45–<55 Severe; ≥55 No Travel
  - Rain: <0.10 Low; 0.10–<0.25 Moderate; 0.25–<0.50 High; 0.50–≤1.00 Severe; >1.00 No Travel
  - Snow: <0.5 Low; 0.5–<1.0 Moderate; 1.0–<2.0 High; 2.0–≤3.0 Severe; >3.0 No Travel
- Reason: at an exact boundary the higher (safer) category wins; matches
  the table's explicit "<" / ">" edges. No rounding before classification.

## D2. Load rule comparisons are strict ">"
- Problem: 30,000 lb and 40,000 lb exactly.
- Decision: apply literally — >30,000 and >40,000; exactly 30,000/40,000
  does not trigger. Wind ≥55 is No Travel for any load.
- Reason: assessment text says ">30,000 lb" and ">40,000 lb".

## D3. No Travel in recommendation
- Problem: official ranking lists Severe/High miles, average risk, time;
  it does not say where No Travel sits.
- Decision (precautionary, documented): a route containing any
  No Travel checkpoint is not eligible for a "safe" recommendation.
  If all routes are ineligible, show "postpone / replan" instead of
  recommending the least-bad route as safe.
- Reason: recommending a No Travel route as safe would contradict the
  rule's meaning.

## D4. Missing weather data
- Decision: missing forecast = Unknown, never 0/Low. Unknown miles are
  tracked separately; a route with incomplete coverage is flagged and
  excluded from safe recommendation.
- Reason: converting API failures into "safe" results is dangerous.

## D5. Risk miles per segment
- Decision: segment between consecutive checkpoints takes the higher
  risk of its two endpoints (precautionary). Category miles sum to
  route length. Average risk is distance-weighted, not per-checkpoint.
- Reason: last segment length differs; distance weighting is correct.

## D6. Units
- Internal units: wind mph, rain in/hr, snow in/hr, load lb, distance miles.
- Open-Meteo returns wind in km/h (convert ÷1.609344 → mph unless
  requested in mph), rain in mm (÷25.4 → in), snowfall in cm (÷2.54 → in).
  Always read `hourly_units` from the response before converting.
- Reason: assessment thresholds are imperial.

## D7. Routing provider
- Options considered: OpenRouteService (free key, alternatives support),
  TomTom (truck routing, needs key/account), OSRM public demo (no
  alternatives guarantee).
- Decision: evaluate OpenRouteService first (already in the 4-day plan,
  free tier, supports alternative routes); keep provider behind an
  internal normalized model so it can be swapped. Final choice recorded
  after a real authenticated test (task 021/022) — blocked on user's key.

## D8. Weather provider
- Decision: Open-Meteo (free, no key, hourly forecasts, multi-location).
- Reason: no key needed, covers 0–48h slider and checkpoint ETAs.

## D9. Time handling
- Decision: store/compute in UTC internally; keep the user's chosen
  departure timezone for display. Weather is matched to each
  checkpoint's ETA, not to request time.
