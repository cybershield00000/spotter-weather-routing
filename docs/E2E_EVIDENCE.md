# End-to-End Evidence — Backend (task 060) + Frontend (task 079)

Sanitized summary of live runs of `POST /api/v1/plan/` through the
Django test client against real providers (Nominatim geocoding,
OSRM demo routing, Open-Meteo weather). No secrets, no API keys
(OSRM/Open-Meteo/Nominatim need none). Date: 2026-12-05.
These were LIVE network calls, not mocks; mocked coverage lives in
`backend/tests/` (154 tests after Phase 8).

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

## Honest limits observed

- OSRM demo alternatives are best-effort (1–2 routes here).
  Update 2026-12-05: ORS key configured (task 022 done); live
  Dallas→Houston returned 2 routes (ORS truck + OSRM) — ORS
  alternatives are capped at ~100 km route distance (D15), so
  long trips get 1 ORS route + OSRM supplementation. Shortfalls
  are always warned, never fabricated.
- Per-point ETAs are proportional estimates
  (`timing_is_estimate: true`), disclosed in every response.
- Weather/risk values reflect the live forecast at run time and
  will differ on later runs; the checks above verify internal
  consistency (thresholds, sums, ranking), not forecast accuracy.
