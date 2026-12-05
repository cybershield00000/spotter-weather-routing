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

## D7. Routing provider (evaluated in Phase 3, task 021)
- Options compared:
  - **OpenRouteService**: free tier with API key (signup required),
    `driving-hgv` truck profile, `alternative_routes` with target_count.
    Best fit, but needs the user's own key (task 022, pending user).
  - **TomTom**: real truck routing (`travelMode=truck`, alternatives),
    but needs a key/account and has no usable free path without signup;
    not implemented.
  - **OSRM public demo**: no key, `alternatives` parameter, but car
    profile only (truck height/weight restrictions NOT enforced),
    fair-use demo server, alternatives are best-effort (live test
    2026-12-05: Dallas→Houston returned 1 route, LA→SF returned 2).
- Decision: provider abstraction (`planner/routing/providers.py`) with
  OSRM demo as the no-key working default so the app runs end-to-end
  today, and OpenRouteService as primary when `ROUTING_API_KEY` is set
  in `.env` (ORS failures fall back to OSRM with a disclosed warning).
  All provider output is normalized into the internal `Route` model
  (task 027), so swapping providers does not touch risk logic.
- Load weight note: the assessment's load weight is cargo weight, not
  vehicle gross weight; it is used only by the risk rules (D2), never
  sent to the routing provider as a vehicle weight.
- Cumulative distance (task 029): haversine along the returned
  polyline; may differ slightly from the provider's road-network
  total, which remains the authoritative `distance_miles`.
- Timing (task 030): neither OSRM demo nor ORS returns per-geometry-
  point travel times in the responses we consume, so per-point ETAs
  are estimated proportionally to cumulative distance and flagged
  `timing_is_estimate: true` in API responses.

## D8. Weather provider (implemented in Phase 4, tasks 036-040)
- Decision: Open-Meteo (free, no key, hourly forecasts, multi-location).
- Reason: no key needed, covers 0–48h slider and checkpoint ETAs.
- Terms check (2026-12-05): Open-Meteo's free API is offered for
  non-commercial use without a key; this assessment project uses it
  within those terms, with batched/deduplicated requests and a
  15-minute in-process cache to stay well inside fair-use limits.
  A commercial deployment would need Open-Meteo's commercial terms.
- Variables: `wind_speed_10m`, `wind_gusts_10m`, `rain`, `showers`,
  `snowfall`, `weather_code`. Only `wind_speed_10m` drives the
  official risk rules; gusts are display-only (task 037).
- Rain + showers (task 038): Open-Meteo's `rain` and `showers` are
  disjoint preceding-hour accumulations (their sum plus snow water
  equivalent equals `precipitation`), so rain rate = rain + showers
  with no double counting; `snowfall` (new-snow amount, not ground
  depth, not water equivalent) is the snow rate, kept separate.
- ETA matching (task 039): wind/gusts/weather_code are instantaneous
  at the stamped hour — wind and gusts are linearly interpolated
  between adjacent hours, weather_code takes the nearest hour
  (ties to the later hour). Rain/showers/snowfall are accumulations
  over the preceding hour (stamp T covers (T-1h, T]), so an ETA is
  matched to the first stamp at or after it. A checkpoint's weather
  is returned only when wind, rain, and snow are all known;
  otherwise it is Unknown (D4).
- Batching/coverage (task 040): coordinates rounded to 4 decimals
  (~11 m) are deduplicated across all routes, requested in chunks
  of at most 100 locations, and cached for 15 minutes
  (`OPEN_METEO_CACHE_TTL_SECONDS`). The requested range covers all
  checkpoint ETAs plus the 0–48 h frame window (frame 0 = departure
  floored to the hour, UTC). Coverage is reported per route and
  overall; provider failure leaves every checkpoint Unknown with a
  warning — the plan request itself still succeeds.

## D9. Time handling (implemented in Phase 4, task 035)
- Decision: store/compute in UTC internally; keep the user's chosen
  departure timezone for display. Weather is matched to each
  checkpoint's ETA, not to request time.
- Details: the API accepts an optional IANA `departure_timezone`.
  A naive `departure_at` is interpreted in that zone (UTC when none
  is given — never the server zone, never assumed from the origin
  city); an offset-aware `departure_at` keeps its instant. Responses
  carry UTC times plus `*_local` renderings in the display zone.
  Because matching uses the UTC instant, the display zone cannot
  shift which forecast hour is matched; DST is handled by
  `zoneinfo` (e.g. America/Chicago is UTC-6 in winter, UTC-5 in
  summer).

## D10. Checkpoint sampling (Phase 4, tasks 031-034)
- Decision: checkpoint distances use the provider's distance scale
  (`Route.distance_miles` authoritative); each distance maps to the
  same fraction of the haversine polyline length, and coordinates
  are linearly interpolated inside the containing geometry segment.
  Origin and destination are always included; an exact-multiple
  route length does not duplicate the destination (110 mi @ 25 mi →
  0, 25, 50, 75, 100, 110). ETAs reuse the task-030 timing model
  (provider per-point times when present, else proportional to
  distance, flagged `timing_is_estimate`).

## D11. Average risk with Unknown miles (Phase 5, task 050)
- Problem: distance-weighted average risk when some segments are Unknown.
- Decision: `average_risk` = Σ(segment_miles × score) / known_miles,
  i.e. averaged over known miles only, always shipped with
  `average_risk_known_miles` and `average_risk_coverage_ratio`.
  It is null when no miles are known. A partial average is never
  presented as a full-route average; routes with any Unknown miles
  are ineligible anyway (D4), so ranking never compares a partial
  average against a complete one.
- Reason: dividing by total miles would silently treat Unknown as
  score 0 (Low) — exactly the failure D4 forbids.

## D12. Provider resilience + checkpoint cap (Phase 6, tasks 058-059)
- Decision: all provider HTTP goes through one retry policy
  (`planner/http_utils.py`): at most 2 retries, only on transient
  failures (HTTP 429/500/502/503/504, timeout, connection error),
  exponential backoff, `Retry-After` respected but capped at 2 s so
  a broken provider cannot stall a request. Timeouts map to the
  structured code `provider_timeout`; 401/403 to `auth_failed`;
  429 to `rate_limited`. Weather failures still degrade to Unknown
  checkpoints (D4), never to an HTTP error.
- Checkpoint cap: 500 checkpoints per route
  (`MAX_CHECKPOINTS_PER_ROUTE`). Exceeding it returns
  `too_many_checkpoints` (400) asking for a larger interval;
  checkpoint counts are never silently reduced.
- Forecast-frame risk: each frame point carries a risk object for
  the Phase 7 slider/heatmap. It is display-only; recommendation
  always uses ETA-matched checkpoint risk.
- Reason: bounded, honest failure behavior without sacrificing
  calculation correctness for speed.
