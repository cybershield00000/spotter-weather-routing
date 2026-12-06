# RouteShield verification evidence

Each section records the revision and conditions it verified. Earlier
provider counts, browser limitations and test totals are historical;
they do not describe every later release or every possible trip.

## Android phone check reported by the owner — 2026-12-06

The owner reported testing successfully on their own Android phone and
supplied four screenshots, which were reviewed. The owner operated the
phone; the reviewer did not. The screenshots showed:

- A **Current location** origin and **Map point** destination, with the
  backend connected and a successful three-route plan.
- Route A using ORS `driving-hgv`; routes B and C using OSRM car
  profiles, with their limitations disclosed.
- Arrival-time weather coverage of **18/18 (100%)**.
- Rendered origin/destination pins, routes and checkpoint layers.
- The heatmap slider at **+21 hours**, with displayed-hour coverage of
  **18/18 (100%)**.

This closes the earlier basic physical-phone/current-location check
as owner confirmed, supported by screenshot review. It does not claim
that every phone interaction or native permission-failure case was
tested. Location rejection, timeout and callback-race coverage remains
the automated mocked coverage described below. The owner's Loom
recording remains pending. Earlier pending-phone observations are
preserved as the state at those verification stages.

## Map and current location — 2026-12-06

### Revision and automated checks

- Feature commit: [`22f1f08`](https://github.com/cybershield00000/spotter-weather-routing/commit/22f1f082698525a779c0ed1605b26a98e6161e86),
  tested tree `207366115f41d540fa25da6c6f693c68be772f98`.
  Merged through [PR #2](https://github.com/cybershield00000/spotter-weather-routing/pull/2)
  as [`b878e12`](https://github.com/cybershield00000/spotter-weather-routing/commit/b878e12003a7a0cbce6524b46f8a864481c99672).
- [Push CI](https://github.com/cybershield00000/spotter-weather-routing/actions/runs/47624865637)
  and [PR CI](https://github.com/cybershield00000/spotter-weather-routing/actions/runs/47624887601)
  both passed. [Main CI](https://github.com/cybershield00000/spotter-weather-routing/actions/runs/47624971895)
  also passed on the exact merge commit `b878e12`.
- Independent local checks: **340 backend tests passed** in 21.20 s,
  with 47 known test-environment warnings; Django system checks and
  Ruff passed. Frontend: **41 utility checks and 40 component tests
  across seven files passed**; the component run took 2.12 s. Frontend
  lint, TypeScript and the production build passed. These timings
  describe the test environment, not application response guarantees.

### Hosted assets and API

[Vercel deployment](https://vercel.com/anas-project1/spotter-weather-routing/NAU8baZ9YtjEUGbeZ52U8w7La9kY)
reported successful completion for `b878e12`. The public app's served
assets matched the production build made with `VITE_API_BASE_URL=""`:

| Asset | Bytes | SHA-256 |
| --- | ---: | --- |
| `index-CcLK3icA.js` | 414,832 | `b074193b644a6d3fd71598a5dc9890361d1f1174c233187adcca0a5d8023068d` |
| `index-xNgfaNZJ.css` | 29,511 | `8e1931ce8ea3edbd168563c389b3281a9981c3f16195b4f8829149fd8d51646c` |

`GET /api/v1/health/` returned HTTP 200 with `{"status":"ok"}`.
The reported Texas-to-Palestine coordinate case used this request:

```json
{
  "origin": {"lat": 31.030974, "lon": -98.326329, "name": "Texas, USA"},
  "destination": {"lat": 32.132392, "lon": 35.262925, "name": "Palestine"},
  "departure_at": "2026-12-07T10:00:00",
  "departure_timezone": "Asia/Jerusalem",
  "load_lb": 20000,
  "sampling_interval_miles": 25
}
```

It returned HTTP 404 in 4.33 s with
`error.code: "no_route_found"` and a message asking the user to check
the selected locations and choose connected roads. This is an observed
provider outcome for that request, not a claim that every selected
map point is routable.

### Live desktop interaction check

The production app was exercised in a real desktop browser at
**1363 × 936**. Two map clicks, each followed by confirmation, selected
Origin `(32.77371, -96.79745)` near Dallas and Destination
`(32.75465, -97.33234)` near Fort Worth. The submitted trip used
**2026-12-06 10:53 Asia/Hebron**, **20,000 lb** and **25-mile** sampling.

The plan succeeded with two distinct ORS `driving-hgv` routes and
arrival-time weather coverage **6/6**. The interface retained its
two-route warning rather than implying that three were available:

| Route | Displayed distance | Displayed travel time | Recommendation |
| --- | ---: | ---: | --- |
| A | 32 mi | 39 min | Recommended |
| B | 36 mi | 46 min | Alternative |

The following interactions were observed:

- Route A's 25-mile checkpoint popup opened and showed arrival at
  11:23 in the trip timezone, Low risk, 9.1 mph wind and zero rain/snow.
- The slider's End key selected +48 hours, displaying December 8 at
  10:00 AM. Home restored +0 hours. The recommendation did not change.
- **Edit trip → Choose origin on map → ArrowLeft → Use map center**
  staged `(32.77385, -96.82474)`. Escape discarded the draft, retained
  the original Origin, removed the map's selection-mode class and
  returned focus to **Choose origin on map**. No stale-result banner
  appeared, since the endpoint had not been changed.
- The document had no horizontal overflow at the tested viewport.
  Date and time inputs had `dir="ltr"`.

Browser-location success, denial, timeout and late-callback cases were
covered with mocked geolocation in component tests. This desktop pass
does not establish a successful native location-permission prompt or
a physical device location reading. Physical-phone touch/layout and
native picker verification, and the owner's Loom, remain pending.

## Public repository access — 2026-12-05

The owner authorized making the repository public. GitHub settings and
the repository badge both showed **Public**. Fresh anonymous requests
with no Authorization or Cookie headers returned HTTP 200 for GitHub's
repository metadata and the raw README. The metadata reported
`private: false` and `visibility: public`.

At verification, `main` was `f748b61f66d206979dc8ec51382415bc2a9e094b`
(tree `c407524ab7bb8d5efa5a9afe717a0edd2504f3da`). This closes the
assessor repository-access item. The earlier pending-access observation
below remains a record of its original verification stage; Loom and
physical-phone verification are separate outstanding items.

## Review fixes — deployed 2026-12-05

### Revision and automated checks

- Implementation: [`e8027a0`](https://github.com/cybershield00000/spotter-weather-routing/commit/e8027a0f94216aee344b0adde727d1b69b94ad43),
  merged through [PR #1](https://github.com/cybershield00000/spotter-weather-routing/pull/1).
- Deployed code revision: [`d26ca0a`](https://github.com/cybershield00000/spotter-weather-routing/commit/d26ca0a5a6d09593c05c0110da5ab570953a6404).
  Its source tree, `bd7b3924dc19bd38e909d6752afa881efa4b6ca5`, exactly
  matches the locally tested tree.
- [Main CI run](https://github.com/cybershield00000/spotter-weather-routing/actions/runs/47551877030):
  backend and frontend passed. Both the branch and PR checks passed
  before the merge as well.
- Fresh Python 3.12 virtual environment and isolated frontend dependency
  directory: pinned `pip install -r backend/requirements.txt` and
  `npm ci` succeeded. This local check used a verified source snapshot,
  not an authenticated fresh Git clone. GitHub CI separately checked out
  the commit and installed its dependencies.
- Django migrations and system checks passed. Backend: **316 tests
  passed**; Ruff passed. The local test run reported 43 warnings for
  uncollected admin static files and deliberately self-signed loopback
  HTTPS fixtures; there were no failed tests.
- Frontend: **41 utility checks and 14 component tests passed**, with
  lint, TypeScript and the production build passing. Component tests
  include preserved form state, late results, stale-result labels and
  recommendation details; Leaflet unit tests still use mocked layers.
- An independent geometry probe confirmed that same-road backtracking
  and an out-and-back spur are rejected as optional alternatives, while
  a genuinely different corridor remains eligible.

### Deployment identity and place search

[Vercel deployment](https://vercel.com/anas-project1/spotter-weather-routing/AepacF4a8QAqGkeFUYWjoSTWB5Dr)
reported success for `d26ca0a`. The public app's JavaScript and CSS
matched the fresh same-origin production build byte for byte:

| Asset | SHA-256 |
| --- | --- |
| `index-CTrZBDFn.js` | `231723c68e1b057b1b7d6ea2fa5b9ab290a5ab3b09911911613fe8174b22f8c2` |
| `index-qkMkT1sD.css` | `3e5b547628ef19254e52d63c9bfd386bd69f0c8666737014e8dc036fcb3bc620` |

`GET /api/v1/health/` returned HTTP 200 with `{"status":"ok"}`.
Explicit Dallas and Houston searches returned HTTP 200 with
`provider: "ors-pelias"`. No provider credentials were read or exposed
by this verification. The existing server key was used by the app.

### Live long-trip check

The hosted API was called with the selected Pelias city coordinates:
Dallas `(32.736212, -96.784359)` to Houston
`(29.784753, -95.361416)`, departing **2026-12-06 08:00
America/Chicago**, **20,000 lb**, **50-mile** checkpoint interval.
These city centroids differ from earlier Nominatim selections, so this
is a current integration check, not a same-coordinate timing benchmark.

The request returned HTTP 200 in **5.78 seconds**, **210,378 bytes**,
**three routes**, ETA weather coverage **19/19**, and **49 forecast
frames**:

| Route | Provider / profile | Miles | Travel time | ETA weather |
| --- | --- | ---: | ---: | ---: |
| A | ORS / truck (`driving-hgv`) | 235.48 | 16,523 s | 6/6 |
| B — recommended | OSRM / car | 233.97 | 15,032.1 s | 6/6 |
| C — via-route option | OSRM / car | 290.56 | 23,816.4 s | 7/7 |

All three had Low risk in this forecast. Route B won on travel time
after the preceding risk fields tied. The response disclosed both
car profiles and the provider-calculated intermediate route. It did
not claim verified truck restrictions for OSRM routes.

The recorded response was checked independently for finite geometry,
ordered checkpoint ETAs, risk-mile totals, frame/location alignment,
recommendation eligibility and the response-size budget. Dedupe kept
all three geometries, and the optional third route did not simply
contain an already accepted corridor. These checks passed.

### Live desktop interaction check

The public release was exercised in a real desktop browser at
**1363 × 936**. Dallas and Fort Worth were selected through the
explicit search UI. The trip actually displayed **2026-12-05 21:09
America/Chicago**, **20,000 lb**, with a **25-mile** interval.

| Route | Provider / profile | Displayed miles | Displayed duration |
| --- | --- | ---: | ---: |
| A | ORS / truck | 37 | 51 min |
| B | ORS / truck | 41 | 55 min |
| C — recommended | OSRM / car | 36 | 48 min |

ETA coverage was **9/9**. The result collapsed the editor, preserved
the selected place names and focused the results heading. The short
explanation named the actual travel-time tie-break; the car-profile
limitation stayed visible outside expandable notes.

Selecting **A → B → C → A** and clicking the shared origin marker
opened the corresponding route's checkpoint each time. The slider
moved from **0 to 48 hours and back** with the displayed-hour label
and coverage updating; the arrival-time recommendation remained
unchanged. Editing the load to **21,000 lb** displayed the previous-
result warning, and restoring **20,000 lb** cleared it. Reopening the
editor preserved values. The desktop document width matched the
viewport, with no horizontal document overflow observed.

This does not establish physical-phone or native mobile date/time
picker behavior. The browser automation's date/time fill did not
persist into React state, so that attempted edit is not counted as a
successful date/time interaction; the actual displayed trip is
recorded above. The API's explicit future-dated request was checked
separately. A focused diagnostic of the actual TripForm component
confirmed that both input/change event paths update the date/time,
submitted payload and stale-result state, and preserve those values
after a load edit. A DOM-only value assignment reproduced the
automation's reset pattern; no TripForm state defect was reproduced.
This component diagnostic does not verify a native picker.
Physical-device input, touch and layout verification,
the owner's Loom and assessor access remain pending.

Three alternatives succeeded in both recorded trips, including a
real via-route option in the long trip. This remains conditional on
roads, provider responses, the detour filters and time budget; it is
not a guarantee of three options for every origin/destination.

## Earlier verification history

The sections below preserve their original observations. Their older
test totals, deployment/provider assumptions and verification gaps
must be read in the context of those revisions.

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
