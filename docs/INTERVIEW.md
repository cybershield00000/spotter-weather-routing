# Interview Guide — RouteShield

Likely technical questions with answers grounded in the actual
code and `docs/DECISIONS.md`. Read `docs/ALGORITHMS.md` alongside
this file. Honest answers beat impressive ones: where something is
an estimate or a documented decision, say so.

## Architecture & stack

**1. Walk me through the architecture.**
React 19 + TypeScript frontend, Django 5.2 + DRF backend. One
planning endpoint orchestrates: validate → geocode (Nominatim) →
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
A plan is a pure function of (origin, destination, departure,
load, interval) plus live provider data. Storing plans would add
staleness questions (weather changes) with no assessment benefit.
SQLite exists only for Django contrib apps; nothing user-facing
is persisted. This also makes free-tier hosting with an ephemeral
filesystem safe (D13).

## Routing & ETAs

**4. How do you get 3 routes? What if the provider returns fewer?**
OSRM `alternatives=2` (or ORS `alternative_routes.target_count=3`
with a key). Responses are deduplicated by a coarse signature
(start/mid/end + distance). If fewer distinct routes come back,
the API returns the actual count with a warning — routes are never
fabricated. Live: Dallas→Houston returned 1, LA→SF and
Dallas→Denver returned 2 (D7).

**5. OSRM is a car profile. Isn't this a truck app?**
Yes — that's the main documented limitation. OSRM demo needs no
key, so the app runs end-to-end today; with a free
OpenRouteService key, routing switches to `driving-hgv` (truck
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

**11. Spotter's table overlaps at boundaries (0.10 in both Low and
Moderate). What did you do?**
Lower bound inclusive, upper exclusive, Severe top inclusive
(rain ≤1.00 Severe, >1.00 No Travel). At an exact boundary the
higher (safer) category wins; no rounding before classification.
Documented as D1 and parametrized in tests (24.99/25, 0.09/0.10,
0.49/0.50, …).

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
actual numbers so it can never contradict the ranking.

## Frontend & heatmap

**17. How does the heatmap work? Is it real data?**
Real frame data only: the API returns 49 hourly frames with every
checkpoint's weather+risk. The canvas layer draws radial blobs
normalized to the official thresholds (55 mph / 1.0 in/hr /
3.0 in/hr / score 4); Unknown points are skipped. The blend
between checkpoints is an interpolation estimate along corridors —
stated in the UI. Slider moves are local state only: zero API
calls, and the recommendation never changes with the slider.

**18. Map performance with many checkpoints?**
Map created once; memoized components; Leaflet canvas renderer;
heatmap layer updates in place on slider moves instead of
recreating routes. Backend caps checkpoints at 500/route. Honest
gap: no automated browser E2E yet (Playwright unavailable in the
build VM) — verified via live API + production preview + bundle
checks; a real-browser pass is still recommended (E2E_EVIDENCE.md).

## Reliability, security, deployment

**19. What happens when a provider fails?**
One retry policy: ≤2 retries, transient only (429/5xx/timeout/
connection), `Retry-After` capped at 2 s. Routing/geocoding
failures → structured 404/502. Weather failure → Unknown
checkpoints + warning, request still succeeds, nothing recommended
as safe. No stack traces ever returned (D12).

**20. Security posture?**
Secrets only in env (`.env` gitignored; history scanned clean);
env-driven CORS allowlist (never `*`); ALLOWED_HOSTS env-driven;
1 MB request cap; 500-checkpoint cap; 200-char name/query caps;
non-finite loads rejected; HTTPS/HSTS/secure cookies in prod with
a fail-loud guard against the dev secret key; no SSRF surface
(only fixed provider base URLs are fetched). `check --deploy`
clean. Full review: `docs/SECURITY.md`.

**21. How is it deployed? What does it cost?**
Render free tier via `render.yaml`: gunicorn web service +
static frontend, $0. Cold starts (~1 min after 15 idle minutes)
are handled with honest UI waiting states — no keep-alive tricks.
Ephemeral filesystem is fine because planning is stateless.
Deployment itself is an owner action (account + Blueprint apply);
prep and instructions are complete (D13, README).

**22. What would you do next with more time?**
Real-browser Playwright E2E; (ORS truck-profile key is configured
in production since 2026-12-05); departure-time search ("find a safer hour") using the
existing 49 frames; traffic-aware ETAs; a managed database only
if saved trips/accounts enter scope.

## Numbers to have ready

- Backend: 251 pytest tests, ruff clean. Frontend: tsc + Vite
  build + oxlint clean + node/vitest tests. CI runs both on
  every push.
- Live E2E: Dallas→Houston (1 route, 238 mi), LA→SF (2 routes,
  tie broken by travel time), Dallas→Denver (2 routes, 795/880 mi,
  recommendation by average risk), Dallas→Fort Worth (3 routes:
  2 ORS HGV + 1 disclosed OSRM car). Details: `docs/E2E_EVIDENCE.md`.
- Evaluation weights: 40% logic / 40% UI+map / 15% code quality /
  5% docs+video — effort was allocated accordingly (risk engine
  and map first, polish second).
