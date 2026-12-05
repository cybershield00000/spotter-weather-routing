# End-to-End Evidence — Backend (task 060) + Frontend (task 079)

Sanitized summary of live runs of `POST /api/v1/plan/` through the
Django test client against real providers (Nominatim geocoding,
OSRM demo routing, Open-Meteo weather). No secrets, no API keys
(OSRM/Open-Meteo/Nominatim need none). Date: 2026-12-05.
These were LIVE network calls, not mocks; mocked coverage lives in
`backend/tests/` (154 tests after Phase 8; 229 after the F01–F16
audit fixes; 251 after the R1–R5 re-audit fixes — see the Batch C
and re-audit evidence sections below).

## Task 079 — browser E2E: honest status (2026-12-05)

Playwright is **not installed** in this VM (no Python/npm Playwright,
no browser binaries), and installing a full browser stack was judged
out of scope for this session. Task 079 was therefore verified with a
documented **manual-equivalent** procedure instead of automated
browser tests. No screenshots were taken (none are faked here).

What WAS verified, live, on 2026-12-05:

1. Backend started (`manage.py runserver`): `GET /api/v1/health/`
   → `{"status":"ok"}`.
2. `GET /api/v1/geocode/?q=Dallas` → real Nominatim candidates with
   city/state/country (Dallas TX, Dallas County IA, …) — the exact
   payload the autocomplete renders.
3. `POST /api/v1/plan/` Dallas, TX → Denver, CO (departure
   2026-12-06 08:00 America/Chicago, 20,000 lb, 50 mi interval) →
   HTTP 200 in 4.6 s: **2 real routes** (795 mi / 14.3 h, 17
   checkpoints; 880 mi / 15.2 h, 19 checkpoints), risk-miles sums
   equal route distances, weather coverage 36/36, **49 forecast
   frames** (36 points in frame 0), recommended `route-2` (lower
   average risk 0.11 vs 0.19 after Severe/High ties), honest
   warnings (OSRM returned 2 of 3 routes; ETAs are estimates).
   Sample checkpoint 0: wind 12.05 mph → Low ✓.
4. Frontend production build served via `vite preview`
   (http://127.0.0.1:4173/): HTML loads with the RouteShield title;
   the JS bundle was grepped and contains the real UI strings and
   endpoints (`Find Safest Route`, `/api/v1/plan/`, `/api/v1/geocode/`,
   `/api/v1/health/`, `Forecast time`, `Recommended`, OSM tile URL +
   attribution) and **no Spotter branding**.
5. `npm run build` (tsc + Vite) and `npm run lint` (oxlint) pass;
   backend `pytest` 154 passed, `ruff` clean.

What was **NOT** browser-tested (needs a real browser — recommended
before the Loom recording): actual map tile rendering, marker/popup
clicks, slider drag smoothness, heatmap visuals, mobile layout on a
real device. The code paths for these are exercised by the build,
types, and the live API contract above, but pixel-level behavior is
unverified.

## Run 1 — Dallas, TX → Houston, TX

Request: departure `2026-12-06T08:00:00` in `America/Chicago`,
load 25,000 lb, sampling every 25 miles.

- HTTP 200. Geocoding resolved Dallas (32.7762719, -96.7968559) and
  Houston (29.7589382, -95.3676974) — correct cities; ambiguity
  warnings disclosed (2 candidates each).
- OSRM returned 1 distinct route (shortfall warned, nothing
  fabricated): 238.48 miles, 15,202.5 s (4h 13m), arrival
  2026-12-06T18:13:22Z / 12:13 local. Dallas–Houston is ~240 mi /
  ~4 h by road — consistent.
- 11 checkpoints (0, 25, …, 238.48 mi), ETAs monotonic, last ETA =
  route arrival. Weather coverage 11/11.
- Spot checks (manual): checkpoint 0 wind 12.05 mph, rain 0, snow 0
  → Low ✓ (12.05 < 25). Midpoint checkpoint (125 mi) at
  (31.213452, -95.99692) — on the I-45 corridor between the cities ✓,
  wind 10.74 mph → Low ✓. Gusts (23–26 mph) correctly ignored for
  classification.
- Risk miles: low 238.48, all other categories 0; sum = 238.48 =
  route distance ✓. Average risk 0.0, coverage ratio 1.0.
- Recommendation: `route-1` (only route), reason generated from the
  actual numbers ("0.00 severe miles, 0.00 high miles, average risk
  0.00, travel time 4h 13m").
- 49 forecast frames, reference 2026-12-06T14:00:00Z (departure
  hour, UTC).

## Run 2 — Los Angeles, CA → San Francisco, CA

Request: departure `2026-12-06T08:00:00` in `America/Los_Angeles`,
load 45,000 lb, sampling every 50 miles.

- HTTP 200. Geocoding: Los Angeles (34.0536923, -118.2427676),
  San Francisco (37.7879363, -122.4075201) ✓.
- OSRM returned 2 distinct routes (shortfall from 3 warned):
  route-1 380.57 mi / 7h 06m, route-2 392.79 mi / 7h 21m. Both
  plausible for LA–SF (~380–400 mi, ~7 h) ✓.
- 9 checkpoints per route @ 50 mi; coverage 18/18. All checkpoints
  Low (e.g. wind 7.15 mph < 25 → Low ✓; load rules correctly not
  triggered below 35 mph wind).
- Risk miles sum to each route's distance (380.57 / 392.79) ✓.
- Ranking: severe miles tie (0), high miles tie (0), average risk
  tie (0.0) → shortest travel time wins → `route-1` ✓
  (lexicographic step 4 exercised on live data).

## Mocked-fixture evidence — three distinct alternatives (F05, 2026-12-05)

**This is mocked-fixture evidence, NOT a live provider run** (no
live quota was spent). `backend/tests/test_batch_b_routing.py`
proves the three-alternative path end to end with synthetic
providers:

- `test_f05_three_distinct_alternatives_parse`: an OSRM-shaped
  response with three genuinely different corridors parses to
  three distinct routes (geometry dedupe, F06, keeps all three).
- `test_f05_three_alternatives_end_to_end`: three distinct routes
  flow through `POST /api/v1/plan/` (mocked routing + mocked
  Open-Meteo) and the lexicographic recommendation picks the
  fastest of the equal-risk routes.
- `test_f05_alternatives_rejected_retries_single_hgv_route`: ORS
  error 2004 (alternatives too long) retries once as a single HGV
  route without `alternative_routes` and succeeds.

Live evidence still shows 1–2 routes on the long trips above,
because ORS alternatives are capped at ~100 km route distance and
OSRM alternatives are best-effort. A live short-trip (<100 km)
three-alternative capture has **not** been run; the mocked
fixtures above are the current evidence for the 3-route code path,
and fewer-route output remains honest and warned.

## Batch C evidence (F12–F15, 2026-12-05)

Automated, local evidence only — **no live browser and no real
phone were used**; nothing here claims otherwise.

- **F15 (backend, APIClient):** `tests/test_batch_c_http_errors.py`
  — malformed JSON → 400, XML content type → 415, >1 MiB body →
  413 `request_too_large`, unexpected error → 500 `internal_error`
  with `request_id` and no leaked payload/traceback; `plan_trip`
  asserted not called for the three client-error cases. These
  tests failed (all 500s) before the fix and pass after.
- **F12 (frontend logic):** `frontend/tests/stale-plan.test.mjs`
  — the staleness predicate flips on load/destination/departure/
  interval/timezone changes and stays fresh for identical inputs.
  The banner/chip/popup/badge rendering itself is verified by
  TypeScript build + code inspection, not by a browser.
- **F13 (frontend logic):** `frontend/tests/search-guard.test.mjs`
  — delayed-promise simulation: results after blur or selection
  are dropped, only the latest request is accepted, refocus does
  not resurrect an invalidated request. The viewport-bounded
  desktop layout and `ResizeObserver` → `invalidateSize()` wiring
  are verified by build + code inspection; no narrow-viewport or
  real-device run is claimed.
- **F14 (frontend logic):** `frontend/tests/heatmap-aggregate.test.mjs`
  — reorder and route-duplication invariance, max rule, Unknown
  handling, threshold normalization.
- Suite totals after Batch C: **229 backend pytest tests** (was
  225 before F15), Ruff clean; frontend `npm test` (4 node
  scripts), oxlint clean, production build green. CI runs both
  suites plus the frontend node tests on every push.

## Re-audit evidence (R1–R5, 2026-12-05)

An independent re-audit of commit `e2dcf2f` (11 of F01–F16 closed,
5 partial) produced new counterexamples; fixes R1–R5 (decision
D22) each carry a regression test that fails on `e2dcf2f`:

- **R1 (F06):** late-diverging route pair (direct ~2 mi vs ~3.6 mi
  with a 0.9 mi late detour, identical endpoints) is kept as two
  routes in either input order; same-path/different-density still
  dedupes. `backend/tests/test_reaudit_fixes.py`.
- **R3 (F07):** with a fake transport UNDER the real retry
  helper, attempt starts after 503 are spaced ≥ 1 s (previously
  0.0/0.5/1.0 s); Retry-After 3 s dominates; cached repeats make
  no upstream attempt. Same test file + updated
  `test_batch_b_reliability.py`.
- **R2 (F08):** real loopback HTTP server dripping 1 byte/50 ms:
  a 0.30 s-budget call now aborts within budget + scheduling
  tolerance (previously returned 200 after ~0.96 s). Plus a
  deterministic fake-clock streamed test and a plan-stage budget
  check test (504 `deadline_exceeded`).
- **R5 (F13):** mounted `PlaceInput` tests (vitest + jsdom +
  Testing Library, `frontend/tests/place-input.test.tsx`):
  select-success shows no empty message and keeps name+coords;
  provider failure shows an error state; empty success shows the
  empty message; Escape and blur during a pending search keep the
  list closed. These are DOM tests in jsdom, not a real browser.
- **R4:** malformed `weather_code` degrades to unavailable;
  negative/bool/string/NaN required values become Unknown; a
  malformed location is isolated (100 good series survive);
  negative wind no longer counts as coverage.
- Suite totals after R1–R5: **251 backend pytest tests**, Ruff
  clean; frontend `npm test` (4 node scripts + 6 vitest component
  tests), oxlint clean, production build green.
- Suite totals after T1–T3 (third review of `303b72b`, D23):
  **267 backend pytest tests**, Ruff clean; frontend `npm test`
  (4 node scripts + 8 vitest component tests incl. RouteMap
  selection-ordering with mocked Leaflet layers), oxlint clean,
  production build green. T1 loopback evidence: slow headers,
  slow gzip, plain drip (HTTP+HTTPS) cancel within 0.30 s budget
  + 0.15 s; normal/chunked gzip decode correctly. T3 real-Canvas
  behavior is NOT evidenced here — jsdom/mocked layers only.

## Live three-route demonstration (2026-12-05)

Observed live on the hosted app during the independent re-audit:
Dallas, TX → Fort Worth, TX, departure 2026-12-05 16:56
America/Chicago, load 20,000 lb, 25 mi interval. The app showed
**3 routes found** with ETA weather coverage **9/9**:

| Route | Provider / profile (card) | Distance | Duration |
|---|---|---:|---:|
| A (recommended) | OpenRouteService / truck (driving-hgv) | 32 mi | 40 min |
| B | OpenRouteService / truck (driving-hgv) | 37 mi | 48 min |
| C | OSRM demo / car | 36 mi | 44 min |

The mixed-profile warning was displayed (car-profile comparison
is weather-based; truck suitability not verified for C). This is
one short trip where providers genuinely returned three distinct
alternatives; it does not guarantee three routes for every pair —
long trips still return 1–2 routes with honest warnings (ORS
alternatives cap ~100 km, D15).

## Route-count evidence (final polish, 2026-12-05)

Candidate counts before/after deduplication, measured locally
against the live OSRM demo (no ORS key locally — the key exists
only as a Vercel Production env var; ORS counts below are the
dated live observations from the independent reviews). Script:
`OSRMProvider` raw JSON vs `parse_response` (dedupe) vs module
`get_routes`, `alternatives` as noted.

| Trip | OSRM raw candidates | After dedupe | Final (OSRM path) |
|---|---:|---:|---:|
| Dallas → Fort Worth (short) | 2 | 2 | 2 |
| Dallas → Houston (long) | 1 | 1 | 1 |
| Dallas → Denver (long) | 2 | 2 | 2 |
| Los Angeles → San Francisco | 2 (alternatives=3) | 2 | — |

- Dedupe removed **none** of the raw candidates in these runs:
  the provider's candidate count, not dedupe, is the limiting
  factor. The OSRM demo rejects `alternatives > 3` (HTTP 400);
  `alternatives=3` returned the same counts as `alternatives=2`
  here. The app now requests one buffer candidate
  (`alternatives=3`, capped at 3 after dedupe) so a merged
  near-duplicate can still leave the requested count when the
  provider does return an extra.
- ORS path (live, from the 2026-12-05 independent reviews):
  Dallas → Fort Worth returned 2 ORS HGV routes + 1 disclosed
  OSRM car route = **3**; Dallas → Houston returned **1** ORS
  truck route (238.92 mi, coverage 6/6 at 50 mi interval) with an
  explicit fewer-than-three warning. ORS alternatives are capped
  at ~100 km route distance (D15), so long trips cannot use them.
- Classification: the three-route requirement is **partially
  met** — met when providers genuinely return three distinct
  alternatives (short trips), not met for long trips where they
  return 1–2. The ORS key enables the truck profile; it does not
  guarantee three alternatives. Routes are never fabricated or
  duplicated to fill the count.

## Honest limits observed

- OSRM demo alternatives are best-effort (1–2 routes here).
  Update 2026-12-05: ORS key configured (task 022 done); live
  Dallas→Houston returned 2 routes (ORS truck + OSRM) — ORS
  alternatives are capped at ~100 km route distance (D15), so
  long trips get 1 ORS route + OSRM supplementation. A live
  3-route trip (Dallas→Fort Worth) is documented above.
  Shortfalls are always warned, never fabricated.
- Per-point ETAs are proportional estimates
  (`timing_is_estimate: true`), disclosed in every response.
- Weather/risk values reflect the live forecast at run time and
  will differ on later runs; the checks above verify internal
  consistency (thresholds, sums, ranking), not forecast accuracy.
