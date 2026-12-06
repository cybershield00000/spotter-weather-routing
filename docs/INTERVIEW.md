# Interview Guide — RouteShield

Technical questions to rehearse against the current code and
`docs/DECISIONS.md`. Read `docs/ALGORITHMS.md` alongside this file.
Use the current demonstration's numbers and distinguish a measured
result from an estimate or implementation decision.

## Architecture & stack

**1. Walk me through the architecture.**
React 19 + TypeScript frontend, Django 5.2 + DRF backend. One
planning endpoint orchestrates: validate → geocode (configured
Pelias or Nominatim) →
routes (OSRM/ORS) → checkpoint sampling → ETAs → weather
(Open-Meteo) → risk → lexicographic ranking → JSON response. All
risk logic is backend-only in pure functions
(`backend/planner/risk/`); the frontend renders results and never
computes risk. Providers are normalized at the boundary into an
internal `Route` model, so swapping providers doesn't touch risk
logic. (`docs/ARCHITECTURE.md`)

**2. Why Django + React? Why not one stack?**
The assessment requires React + Django. Within that: Django/DRF
gives validation, structured errors, and a clean service layer;
React + Leaflet gives a responsive map UI. The split also enforces
the key rule — risk is computed once, server-side, and shipped as
data.

**3. Why is planning stateless? No database models?**
The risk and ranking functions are pure (same inputs → same
outputs, no I/O); the planning orchestration around them depends
on live provider data (routes, weather), so a whole plan is not a
pure function. Storing plans would add
staleness questions (weather changes) with no assessment benefit.
SQLite exists only for Django contrib apps; nothing user-facing
is persisted. This also makes free-tier hosting with an ephemeral
filesystem safe (D13).

## Routing & ETAs

**4. How do you get 3 routes? What if the provider returns fewer?**
OSRM `alternatives=3` (one buffer candidate, capped after dedupe)
or ORS `alternative_routes.target_count=3` with a key (ORS caps
alternatives at ~100 km route distance; longer trips get one HGV
route plus OSRM supplementation). If fewer than three survive,
bounded via-point requests can add genuine provider routes. At most
two offset corridors and four optional attempts are allowed, with
distance/duration caps and time reserved for weather (D25).
Deduplication compares the
original polylines symmetrically: vertices are preserved and
segments densified to ≤0.1-mile spacing, then every point must lie
within 0.45 miles of the other route's original segments (the
0.05-mile half-spacing gives an explicit error bound under the
0.5-mile tolerance). Distances are computed in a local
equirectangular projection — an approximation, not a geodesic
guarantee (D23). If fewer distinct routes come back, the API
returns the actual count with a warning — routes are never
fabricated. Report live counts with the tested revision and inputs;
earlier Dallas→Fort Worth and Houston results preceded the via-point
change (`docs/E2E_EVIDENCE.md`).

**5. OSRM is a car profile. Isn't this a truck app?**
Yes — that's a documented routing limitation. OSRM demo routing
needs no key; an OpenRouteService key enables `driving-hgv` (truck
profile) automatically, and ORS failures fall back to OSRM with a
disclosed warning. Load weight is cargo weight used only by risk
rules — it is not gross vehicle weight and is never sent to the
provider (D7).

**6. How are checkpoint ETAs computed?**
Provider per-point times if present (interpolated by distance);
otherwise proportional to cumulative distance:
`elapsed = duration × d/total`. Flagged `timing_is_estimate: true`
in every response. It's an estimate — no traffic model — and the
UI discloses it (D7/D10).

**7. How do checkpoints land exactly on the route?**
Cumulative haversine distance along the polyline; each checkpoint
distance (provider scale) maps to the same fraction of haversine
length, then linear interpolation inside the containing segment.
Origin and destination always included; exact-multiple lengths
don't duplicate the destination (110 mi @ 25 → 0,25,50,75,100,110).

## Weather

**8. Why Open-Meteo?**
Free, no key, hourly, multi-location — covers checkpoint ETAs and
the 0–48 h slider in one batched request. Terms checked for
non-commercial assessment use; requests are deduplicated, chunked
(≤100 locations), and cached 15 min to stay well within fair use
(D8).

**9. How do you match weather to arrival time?**
Two semantics: wind/gusts are instantaneous → linear interpolation
between hours; rain/snow are preceding-hour accumulations → the
first stamp at/after the ETA (14:30 arrival → 15:00 stamp covering
14:00–15:00). A checkpoint needs wind+rain+snow all present, else
Unknown. Timezones: everything UTC internally; the chosen display
zone never shifts matching (D8/D9).

**10. Unit conversions — where do bugs hide?**
Conversion is driven by the response's `hourly_units`, never
assumed: km/h→mph ÷1.609344, mm→in ÷25.4, cm→in ÷2.54. Rain rate =
rain+showers (disjoint components, no double count); snowfall is
new-snow amount, kept separate from rain. Unknown unit → Unknown,
never a guess. All covered by conversion tests.

## Risk engine

**11. Spotter's table writes adjacent bands with shared endpoints
(0.25 ends Moderate and starts High). What did you do?**
Read the table as written: rain Low is strictly below 0.10 in/hr
(`docs/REQUIREMENTS.md`), and the written ranges share endpoints
(0.25 and 0.50 for rain; 1.00 is the inclusive Severe upper bound).
The documented interpretation (D1) uses a lower bound
inclusive, upper exclusive, Severe top inclusive (rain ≤1.00
Severe, >1.00 No Travel) — so at an exact shared endpoint the
higher risk category wins; no rounding before classification.
Parametrized in tests (24.99/25, 0.09/0.10, 0.49/0.50, …).

**12. Load rules: 30,000 lb exactly — triggered?**
No. The rules say `>30,000` and `>40,000`, applied literally with
strict `>`. Tests cover 30000/30001/40000/40001 (D2).

**13. How do factors combine?**
Checkpoint risk = max(wind, rain, snow, load effect). Reasons are
generated from the rules that fired, with values. Segment risk =
higher of its two endpoints (precautionary, D5); category miles
sum to route length.

**14. Average risk with missing data?**
Distance-weighted over known miles only, shipped with coverage
fields; null when nothing is known. Dividing by total miles would
treat Unknown as Low — forbidden by D4. In practice it rarely
matters for ranking because incomplete routes are ineligible (D11).

**15. Where does No Travel sit in the ranking? The spec doesn't
say.**
Correct — so it's a documented precautionary decision (D3): any
No Travel checkpoint → ineligible; all ineligible → recommend
nothing, say postpone/replan. Same for incomplete weather (D4).
Recommending a No Travel route as "safest" would contradict the
rule's meaning.

**16. Why lexicographic ranking instead of a weighted score?**
Because the assessment specifies the order: Severe miles → High
miles → average risk → travel time. A weighted blend could let a
fast route with severe miles beat a safe slow one, which the
official order forbids. The explanation text is generated from the
same unrounded summaries and identifies the first differing field.
Display rounding does not change the comparison.

## Frontend & heatmap

**17. How does the heatmap work? Is it real data?**
Real frame data only: the API returns 49 hourly frames with every
checkpoint's weather+risk. The canvas layer draws radial blobs
normalized to the official thresholds (55 mph / 1.0 in/hr /
3.0 in/hr / score 4); Unknown points render as a gray marker with
a "?" — visibly distinct from Low, never skipped into invisibility.
Each frame carries its own coverage (known/total for the displayed
hour), reported separately from ETA weather coverage (the coverage
at each checkpoint's arrival time, which is what the
recommendation uses). The blend between checkpoints is an
interpolation estimate along corridors — stated in the UI. Slider
moves are local state only: zero API calls, and the recommendation
never changes with the slider.

**18. Map performance with many checkpoints?**
Map created once; memoized components; Leaflet canvas renderer;
heatmap layer updates in place on slider moves instead of
recreating routes. Backend caps checkpoints at 500/route.
Verification scope: the repository has component tests that mock
Leaflet layers, but no committed automated browser E2E suite. Independent
reviews did run the deployed app in a real desktop browser
(2026-12-05: full plan, slider to +48 h, shared-endpoint clicks
A→B→C→A). On 2026-12-06 the owner also confirmed a successful
Android phone flow using current location and a map-selected
destination; screenshots show route results and the heatmap at +21 h.
Device coverage and the distinction between owner-provided and
independent evidence are recorded in E2E_EVIDENCE.md.

## Reliability, security, deployment

**19. What happens when a provider fails?**
Provider calls share a 50 s end-to-end budget. Normal calls permit ≤2 retries,
transient only (429/5xx/timeout/connection). `Retry-After` (seconds
or HTTP-date) is respected as sent — if the required delay exceeds
the remaining budget, the attempt ends with a retryable
`rate_limited` error carrying the timing instead of retrying early
(D17); optional via-point calls have no retries. Routing/geocoding
failures → structured 404/502. Weather
failure → Unknown checkpoints + warning, request still succeeds,
nothing recommended as safe for an incomplete route. A failed weather
batch preserves valid data from the other batches. Plan-stage deadline
exhaustion can return 504; detailed status mappings are in API.md.
Unexpected API exceptions return a generic error with a request ID.

**20. Security posture?**
Secrets belong in the server environment (`.env` gitignored);
env-driven CORS allowlist (never `*`); ALLOWED_HOSTS env-driven;
1 MB request cap; 500-checkpoint cap; 200-char name/query caps;
non-finite loads rejected; HTTPS/HSTS/secure cookies in prod with
a fail-loud guard against the dev secret key. API callers cannot
supply outbound service URLs; those are server configuration.
Public Nominatim is blocked on Vercel because a per-instance gate
cannot enforce an application-wide limit; keyed Pelias is the
normal deployed provider (D24). Secret scans and `check --deploy`
results are dated checks, not permanent guarantees; see
`docs/SECURITY.md` and the release evidence.

**21. How is it deployed? What does it cost?**
The active configuration uses one same-origin Vercel deployment.
`vercel.json` builds the React frontend to
`frontend/dist` and rewrites `/api/*` to `api/index.py`, which
exposes the Django WSGI app as a Python serverless function.
First requests after idle can be slow; the UI shows observable
connecting/elapsed states — no keep-alive tricks. Ephemeral
filesystem is fine because planning is stateless. `render.yaml`
and the Dockerfile remain in the repo as alternative/history
— they are not the active deployment. Hosting-account requirements
and provider quotas can change; use the platform's current terms
(`docs/VERCEL_DEPLOY.md`).

**22. What would you do next with more time?**
Repeatable browser E2E and broader device/browser coverage; departure-time
search ("find a safer hour") using the
existing 49 frames; traffic-aware ETAs; a managed database only
if saved trips/accounts enter scope.

## Evidence to have ready

- The exact demonstrated revision and its CI run. Read test counts
  from that run, along with lint/build results and any warnings.
- A fresh live plan with its inputs, actual route count, provider
  profiles, coverage and first deciding ranking field. Earlier
  provider runs in `docs/E2E_EVIDENCE.md` remain historical evidence,
  not a script for today's recommendation.
- Evaluation weights: 40% logic / 40% UI+map / 15% code quality /
  5% docs+video. The session log does not record durations, so it
  cannot establish the total hours spent or compliance with the
  16-hour limit.
