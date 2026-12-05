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
    Best fit; needs the user's own key (task 022 — done 2026-12-05,
    key in Vercel Production env var `ROUTING_API_KEY`).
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
- **Historical retry policy:** the two-second `Retry-After` cap below
  was removed by D17. Current transport behavior is described in D17,
  D22 and D23; the checkpoint cap remains in effect.
- Original decision: all provider HTTP goes through one retry policy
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

## D13. Hosting: Render free tier (Phase 9, task 086) — superseded in practice
- **Historical account observation, 2026-12-05:** the Render setup requested a credit card for identity
  verification before creating any service; the owner has none, and
  the Hugging Face setup presented a paid PRO requirement. These
  observations do not establish universal or current pricing rules.
  The deployment selected at that stage was **Vercel Hobby**:
  Django as a Python
  serverless function + React static output, same origin — see
  `docs/VERCEL_DEPLOY.md`. The Render evaluation below is kept as
  history; `render.yaml` remains as an alternative path.
- Original decision: host on Render's free tier — Django as a Free web
  service (gunicorn) and React as a free static site (CDN), declared
  in `render.yaml`. No paid plan, no payment method. The owner
  applies the Blueprint from their own Render account (tasks
  087/088 are owner actions; nothing was deployed by the agent).
- Terms verified 2026-12-05 against https://render.com/docs/free
  and https://render.com/docs/static-sites:
  - Free web service spins down after 15 minutes without inbound
    traffic; waking takes about one minute (Render shows a loading
    page to browsers). Spun-down services do not consume the 750
    free instance hours granted per workspace per month.
  - Ephemeral filesystem: local files (including the SQLite DB)
    are lost on redeploy/restart/spin-down. RouteShield planning is
    stateless and stores no user data, so this is acceptable;
    `migrate` runs at build time for Django's contrib tables.
  - Static sites are free, CDN-served, HTTPS by default, and do
    not spin down — only the backend cold-starts.
  - Bandwidth and build minutes count against workspace included
    amounts; without a payment method, exceeding them suspends
    free services/builds for the month instead of billing.
  - Free Postgres (30-day expiry) is not used; the app needs no
    managed database.
  - Render may suspend free services that initiate uncommonly high
    external-API traffic. RouteShield's per-request provider calls
    are bounded (validation, 500-checkpoint cap, batching, 15-min
    weather cache) and assessment traffic is low; documented as a
    residual risk in docs/LIMITATIONS.md.
- Cold-start UX (task 089): the frontend retries the health check
  for ~36 s with a "waking up" status, shows elapsed time plus a
  cold-start explanation after 8 s of planning, and times out plan
  requests client-side after 120 s with an honest message. No
  keep-alive pinging is used — it would burn the 750 free hours
  and work against the free tier's intent.
- Version pinning: Render's default Python for new services is
  3.14.x, newer than the tested 3.12 line, so `render.yaml` pins
  `PYTHON_VERSION=3.12.3` (plus `backend/.python-version`) and
  `NODE_VERSION=24.22.1` to the locally tested versions.
- Reason: $0, GitHub-linked deploys, managed TLS, and both halves
  of the stack fit the free tier without code changes.

## D14. Production security hardening (Phase 9, tasks 081/084/085)
- Decision: production behavior is env-driven with fail-loud
  guards (full review in docs/SECURITY.md): env-based
  `CORS_ALLOWED_ORIGINS`/`CSRF_TRUSTED_ORIGINS`, 1 MB request-size
  limits, HTTPS redirect + secure cookies + HSTS when
  `DEBUG=False` (health endpoint exempt for platform checks),
  `ImproperlyConfigured` if production would run with the dev
  secret-key fallback, WhiteNoise for static files under gunicorn,
  200-character caps on place names/geocode queries, and rejection
  of non-finite load weights.
- `manage.py check --deploy` under production-like env reports no
  issues; gunicorn smoke-tested locally (health 200, HTTP→HTTPS
  301). Repository + history secret scan is clean (task 082).
- SPA routing: the frontend has no client-side router (single
  view), so no rewrite rules are needed on the static host. If
  routing is added later, add a `/* → /index.html` rewrite in the
  Render Dashboard (Redirects/Rewrites) — noted in README.
- Reason: assessment-grade hardening without changing any
  calculation behavior; local development stays zero-config.

## D15. ORS alternative_routes 100 km cap + OSRM supplementation
- Decision: OpenRouteService rejects `alternative_routes` with HTTP
  400 (error 2004) when the approximated route distance exceeds
  100,000 m, which broke every long truck trip (e.g. Dallas→Houston)
  and silently fell back to OSRM. The ORS provider now estimates the
  straight-line distance (haversine) and only requests alternatives
  when it is under 90 km (road distance exceeds straight-line).
- When ORS returns fewer routes than requested (single truck route on
  long trips), `get_routes()` supplements with OSRM alternatives:
  ORS routes first, merged and deduped by route signature, capped at
  `max_routes`, ids renumbered, with a warning disclosing the mix
  (ORS alternatives limited to <100 km; extras are OSRM car profile).
  Supplementation is best-effort: OSRM failure keeps the ORS routes
  with a disclosed warning. Short-route ORS behavior, the no-key OSRM
  path, and the ORS-failure → OSRM fallback are unchanged.
- Reason: the assessment needs up to 3 options for long trips; the
  truck-profile route stays primary and nothing is fabricated.

## D16. Full precision through the decision pipeline; missing component = Unknown (audit F01/F02, Batch A)
- Decision: weather values keep full numeric precision through
  classification, risk-mile aggregation, eligibility, and the
  lexicographic ranking; rounding happens only when formatting
  display values. A missing rain/showers component makes the summed
  precipitation Unknown (never silently zero) — a component is
  replaced by zero only if the provider contract proves "absent"
  means zero, which Open-Meteo does not.
- Reason: pre-decision rounding flipped boundary classifications
  (rain 1.00004 → Severe instead of No Travel) and ranking ties;
  a missing precipitation component produced Low + a
  recommendation from data that never arrived.

## D17. End-to-end request deadline + honest Retry-After (audit F08, Batch B)
- Decision: one monotonic deadline per plan request
  (`PLAN_DEADLINE_SECONDS`, default 50 s — safely under this
  project's `maxDuration: 60` Vercel configuration, which is a
  project setting rather than a universal Hobby-plan maximum —
  with a 2 s reserve for serialization/error responses),
  propagated through geocoding, routing, fallback, and weather. Every attempt timeout and backoff is bounded by the
  remaining budget. `Retry-After` (seconds and HTTP-date forms) is
  honored: if it exceeds the remaining budget the request returns a
  retryable structured error carrying `retry_after_seconds` instead
  of retrying early; negative/nonfinite/invalid delays are rejected.
- Reason: unbounded per-provider retries could consume ~123 s of
  routing alone — past the hosting limit — and capped Retry-After
  handling retried rate-limited providers after 2 s regardless.

## D18. Normalized forecast payload + response byte budget (audit F09, Batch B)
- Decision: checkpoint locations/metadata are sent once
  (`forecast_locations`); the 49 frames carry compact numeric value
  arrays aligned by index (`forecast_value_fields` legend), with
  per-frame coverage. Production serialization is checked against
  a documented budget of 4,000,000 bytes (`PLAN_MAX_RESPONSE_BYTES`),
  safely under Vercel's 4.5 MB response limit; over-budget requests
  fail loudly with `response_too_large` — risk checkpoints are
  never silently dropped to fit.
- Reason: repeating full per-point objects across 49 frames
  generated >5.6 MB responses for in-cap trips, which the hosting
  platform would reject.

## D19. Explicit place search, no autocomplete (audit F07, Batch B)
- Decision: the place inputs never search while typing. A lookup
  runs only on Enter or the Search button; results are cached and
  rate-controlled server-side. The rate limiter is per-instance
  (serverless instances do not share memory), so it bounds each
  instance's Nominatim traffic but cannot enforce a global
  1 request/second aggregate across instances — documented as a
  remaining limitation rather than claimed solved.
- Reason: Nominatim's public usage policy prohibits autocomplete
  against the public endpoint and caps aggregate application
  traffic at 1 request/second; debounced typing searches violated
  both conditions.

## D20. Per-route provenance and recommendation wording (audit F04, Batch B)
- Decision: every route carries `provider`, `vehicle_profile`,
  `timing_is_estimate`, and `limitations`, shown on its card and
  popups; `data_sources.routing` lists every provider actually
  used. When car-profile (OSRM) routes are compared alongside
  truck-profile (ORS `driving-hgv`) routes, the recommendation is
  a *weather* comparison: a car route is never presented as
  verified for truck height/weight/legal restrictions.
- Reason: mixing vehicle models in one ranking without per-route
  identity made "safest route" claim more than the data supports.

## D21. Batch C UI/API honesty rules (audit F12–F15)
- Decision (F12): a plan result is bound to a snapshot of its
  submitted inputs. After input edits, a pending request, or a
  failed replanning, the previous result remains visible but is
  labeled "Previous result — not recalculated for current inputs"
  (sidebar banner, map chip, popups, Recommended badge).
- Decision (F13): on desktop the app area is bounded to the
  viewport height with an independently scrolling sidebar; the map
  calls `invalidateSize()` on container resize (ResizeObserver).
  Place searches are invalidated on blur-outside, selection, and
  submit, and results are accepted only while the field is focused
  and the request is current — a delayed response never reopens
  the suggestion list. Mobile keeps a deliberate stacked layout;
  no real-phone test is claimed.
- Decision (F14): heatmap samples are aggregated per location
  before drawing with a max rule (known beats Unknown), so
  reordering points or duplicating a route cannot change the color
  meaning at a location. The heatmap is described as approximated
  corridor samples, not an interpolated forecast.
- Decision (F15): DRF client errors keep their status codes in the
  API error format (malformed JSON 400, unsupported media 415);
  bodies over the kept 1 MiB limit return explicit 413
  `request_too_large`; unexpected errors return 500
  `internal_error` with a `request_id` and are logged without the
  request payload.
- Reason: an unlabeled stale recommendation, a layout that pushed
  the map off-screen, order-dependent heat colors, and client
  errors masquerading as server errors all mislead the user about
  what the app actually computed.

## D22. Re-audit fixes R1–R5 (independent re-audit of e2dcf2f)
- Decision (R1/F06): route deduplication is a symmetric, complete
  geometry comparison — every resampled point of each route must
  lie within tolerance of the other route's polyline, in both
  directions (grid-indexed point-to-segment distance). The earlier
  zip(strict=False) pairing discarded the longer route's tail.
- Decision (R3/F07): the Nominatim rate limiter is an
  `attempt_gate` inside the retry helper, applied to EVERY
  upstream attempt including retries after 503/429. It remains
  per-process: serverless instances do not coordinate, so a
  global 1 req/s aggregate is still not enforced (documented
  limitation, not claimed solved).
- Decision (R2/F08): each provider attempt has a TOTAL transport
  deadline (connect + download) enforced by streamed `raw.read1`
  reads with monotonic clock checks; on expiry the response is
  closed. `plan_trip` also checks the budget between stages and
  before serialization (structured 504 `deadline_exceeded`).
  Retry-After handling (D17) is unchanged. The 60 s figure in
  `vercel.json` is this project's `maxDuration` configuration,
  not a universal Hobby-plan maximum.
- Decision (R5/F13): place search is an explicit state machine
  (idle/searching/results/selected/empty/error); provider failure
  is an error state, never the empty-result message; Escape
  invalidates in-flight searches like blur-outside. Covered by
  mounted component tests (vitest + jsdom + Testing Library).
- Decision (R4): provider weather values are normalized to finite
  non-negative numbers (bools/strings/NaN/negative ⇒ Unknown,
  matching the risk engine); malformed optional `weather_code`
  degrades to unavailable; parse failures are isolated per
  location so successful batches survive.
- Reason: the re-audit proved each of these with counterexamples
  against the F01–F16 fixes (11 closed, 5 partial); each fix has
  a regression test that fails on e2dcf2f
  (`backend/tests/test_reaudit_fixes.py`,
  `frontend/tests/place-input.test.tsx`).

## D23. Third-review follow-up T1–T3 (review of 303b72b)
- Decision (T2/F06, supersedes D22's R1 mechanism): dedupe
  compares ORIGINAL polylines. Each route is densified (original
  vertices kept, segments subdivided to at most 0.1 mi) and every
  densified point must lie within tolerance minus half-spacing
  (0.45 mi) of the other route's original segments
  (grid-indexed). Distance-to-polyline is 1-Lipschitz along a
  segment, so the full original geometry is then within the
  0.5 mi tolerance — an explicit error bound (0.05 mi) below the
  tolerance, conservative in direction (routes 0.45–0.5 mi apart
  stay distinct). 1-mile resampling is no longer used for dedupe:
  it erased a 0.75 mi detour apex between sample marks
  (max sampled offset 0.40 mi) and merged two different routes.
- Decision (T1/F08, supersedes D22's R2 mechanism): per-attempt
  total cancellation = a watchdog thread that `shutdown()`s the
  attempt's registered sockets when the budget expires, plus
  explicit gzip/deflate decompression over
  `read1(decode_content=False)` with per-read clock checks.
  Sockets are registered by one-time wrappers on urllib3's
  `HTTPConnection.connect` / `HTTPSConnection.connect`, active
  only while a per-attempt registry is set in a context variable;
  HTTPS registers the final SSLSocket (the pre-TLS socket object
  is detached and cannot be shut down). This covers response
  headers and compressed bodies, verified on real loopback
  HTTP+HTTPS at a 0.30 s budget (all six review cases cancel
  within budget + 0.15 s). Connect is bounded by the socket
  timeout (= attempt budget); a trickling TLS handshake is
  bounded per-recv by the same timeout, not by the watchdog
  (registration happens when connect returns). Retry-After
  handling (D17) is unchanged. The 60 s `maxDuration` correction
  from D22 stands.
- Decision (T3/F13): selected-route layer priority uses real
  Leaflet ordering — `bringToFront()` on the selected route's
  polyline and checkpoint markers in an effect on selection
  change; JSX sort is retained only for first-render order.
  Initially verified by mounted component tests with mocked
  react-leaflet layers (A→B→C→A). A later independent desktop
  browser review exercised real shared-endpoint clicks; see
  `E2E_EVIDENCE.md`. The mocked tests alone do not prove Canvas
  hit-testing.
- Reason: the third independent review of `303b72b` proved each
  gap with a counterexample (unsampled 0.75 mi apex merged; slow
  headers 0.77 s and slow gzip 0.55 s against a 0.30 s budget;
  shared-destination click opening route A after selecting B).
  Each fix has regression tests that fail on `303b72b`
  (`backend/tests/test_followup_303b72b.py`,
  `frontend/tests/route-map.test.tsx`).
- Remaining at this stage: aggregate Nominatim rate across
  serverless instances was not enforced (per-process gate only,
  D22). D24 changes the deployed provider policy rather than
  claiming a distributed lock. A physical-phone pass remains pending.

## D24. Keyed place search on Vercel

The local default `GEOCODING_PROVIDER=auto` selects HeiGIT Pelias when a
server-side `GEOCODING_API_KEY` or `ROUTING_API_KEY` is present;
the geocoding-specific key takes precedence. The service receives
the key in an Authorization header. The API returns the provider
name and the same candidate schema for both supported geocoders.
The Vercel entry point sets the default provider to `ors` unless the
project environment explicitly overrides it. Missing credentials
therefore return a configuration error instead of changing providers.

Local single-process development can still use Nominatim without a
key. With `VERCEL=1`, public `nominatim.openstreetmap.org` is blocked,
including after a Pelias failure. A separately hosted Nominatim
endpoint is an explicit operator option. The per-process cache and
request gate remain useful traffic reductions, but do not coordinate
multiple workers. This removes reliance on them as a global public
Nominatim policy guarantee; provider quotas and deployment validation
remain separate concerns.

## D25. Bounded via-point route candidates

Native alternatives sometimes return only one usable route. When
the base is at least ten miles and fewer than three distinct options
remain, try up to two offset corridors with intermediate routing
coordinates. Each geometry and duration must come from a new real
provider response. Prefer the HGV profile; label OSRM car fallback.

The candidate phase allows at most four attempts without retries,
four seconds per attempt and twelve seconds in total, while preserving
twelve seconds for the rest of the plan. Accept only valid geometry,
nearby endpoints, at most 35% extra distance and 50% extra duration,
and a route that survives original-polyline deduplication. An optional
candidate is also rejected when it contains an accepted route's entire
corridor within the same geometric bound, regardless of reported
mileage. This excludes same-road backtracking and out-and-back spurs;
native-route deduplication is unchanged. The [algorithm](ALGORITHMS.md)
documents offsets and snap radii. Accepted via-point routes disclose
that stop time is not included.

These limits trade candidate variety against weather-call time and
detour size. They can improve the returned count without guaranteeing
three routes everywhere. Dated live checks must record the actual
result; deterministic candidate tests establish filtering and budget
behavior, not provider availability.
