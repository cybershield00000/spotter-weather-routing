# Known Limitations — RouteShield

Honest limits of the current implementation. RouteShield is a
decision-support tool: it is **not** a guarantee of safe travel and
not a substitute for official weather warnings, road-condition
reports, or driver judgment.

## Routing

- **OSRM public demo is the no-key default.** It uses a *car*
  profile: truck height/weight restrictions are **not** enforced,
  and it is a fair-use demo server, not production infrastructure.
  With a free OpenRouteService key in `.env` (task 022, owner
  action), routing switches to the `driving-hgv` truck profile.
- **Alternatives are provider-dependent (three-route target
  partially met).** Candidate-count evidence
  (`docs/E2E_EVIDENCE.md`, "Route-count evidence (final polish)"):
  OSRM returns 1–2 raw candidates for the representative trips
  (dedupe removed none of them); the demo rejects
  `alternatives > 3`. With the ORS key, short trips can reach 3
  (live Dallas→Fort Worth: 2 ORS HGV + 1 disclosed OSRM car), but
  long trips return 1 truck route + OSRM supplementation because
  ORS caps alternatives at ~100 km route distance (D15), and the
  supplement often matches the same corridor. Each route labels
  its provider and vehicle profile; car-profile routes are not
  verified for truck restrictions (D20). Shortfalls are always
  warned in the response; routes are never fabricated to reach 3,
  and the ORS key does not guarantee three alternatives.
- **Load weight is cargo weight**, used only by the risk rules. It
  is not the vehicle's gross weight and is never sent to the
  routing provider as a vehicle constraint. Truck dimensions
  (height, axle weight, hazmat) are not modeled.
- **Per-point ETAs are proportional estimates** (`timing_is_estimate:
  true`): neither provider returns per-geometry-point travel times
  in the responses consumed, so arrival times assume constant
  average speed along the route. Traffic, stops, and speed-limit
  variation are not modeled.
- Cumulative distance is haversine along the returned polyline;
  the provider's road-network total is authoritative and can differ
  slightly (checkpoint distances are scaled to the provider total).
- **Dedupe geometry bound is projected, not geodesic.** Route
  deduplication densifies the original polylines (≤0.1 mi spacing)
  and compares them in a local tangent-plane projection with an
  explicit error bound (0.45 mi sample tolerance + 0.05 mi
  half-spacing = 0.5 mi) *in projected coordinates*. That is not a
  global geodesic guarantee on Earth's surface (D23).

## Weather and risk

- **Forecast accuracy is Open-Meteo's.** RouteShield verifies
  internal consistency (thresholds, sums, ranking), not forecast
  correctness. Forecasts change between runs.
- **Sampling granularity:** risk between checkpoints is estimated
  by the higher-endpoint segment rule. At a 50-mile interval, a
  localized storm cell between checkpoints can be missed or
  over-extended. Finer intervals (10 mi) reduce this at the cost
  of more weather data (capped at 500 checkpoints/route).
- **Weather is matched at hourly resolution** (interpolated wind,
  preceding-hour rain/snow accumulations). Sub-hourly extremes are
  smoothed away.
- **Unknown is conservative by design:** any missing wind/rain/snow
  value makes the checkpoint Unknown and the route ineligible.
  Provider outages therefore produce "no safe recommendation"
  rather than a best guess. Departures in the past or beyond the
  forecast horizon yield Unknown checkpoints for the same reason.
- Boundary interpretation of Spotter's overlapping table ranges
  (higher category wins at exact boundaries; Severe tops inclusive)
  is a documented decision (D1), not an official clarification.
- The No Travel / incomplete-data eligibility policy (D3/D4) is a
  precautionary decision: the official ranking order does not
  specify where No Travel sits.

## Heatmap

- The heatmap shows **approximated corridor samples**: radial blobs
  around real checkpoint locations along the trip corridors, not a
  full-area forecast grid and not an interpolation between
  checkpoints. Areas away from the routes show no data.
- Samples at shared locations (routes overlapping) are aggregated
  with a max rule before drawing (F14/D21), so color meaning does
  not depend on how many routes pass a point or on draw order;
  neighboring distinct checkpoints still blend visually, which is a
  rendering estimate only.
- Heatmap risk at a slider hour is display data; the
  recommendation always uses arrival-time (ETA-matched) risk.
  Per-frame coverage is reported separately from ETA coverage, and
  Unknown checkpoints render as gray "?" markers, never as Low.

## Hosting (Render free tier, when deployed by the owner)

- **Cold starts:** the free backend spins down after 15 idle
  minutes; the next request takes about a minute. The UI explains
  this while waiting, but first-load latency is inherent to the
  free tier. No keep-alive tricks are used.
- **Ephemeral filesystem:** the SQLite database resets on
  redeploy/spin-down. Planning is stateless and stores no user
  data, so nothing is lost functionally — but there is also no
  persistence for future features (accounts, history) without a
  managed database.
- **750 free instance hours/month** per workspace, plus workspace
  bandwidth/build-minute allowances; exceeding them without a
  payment method suspends free services for the month.
- Render may suspend free services that initiate uncommonly high
  external-API traffic; RouteShield bounds its provider calls
  (validation, caps, batching, caching) but a traffic spike could
  still trip this platform rule.
- Worst-case plan latency: a single plan request is bounded by a
  50 s end-to-end deadline (D17). Per provider attempt, a total
  transport deadline covers connect, response headers and
  compressed body download: a watchdog thread shuts down the
  attempt's sockets at budget expiry and gzip/deflate bodies are
  decompressed explicitly over clock-checked reads (T1/D23,
  loopback-verified HTTP+HTTPS). Connect and TLS-handshake
  phases are bounded by the socket timeout (= attempt budget)
  rather than the watchdog. Exhaustion returns a structured
  error or Unknown-weather result (typical: ~5 s). The frontend
  times out after 120 s with an explanatory message.
- Free-tier CPU/RAM (shared vCPU, 512 MB) limits concurrency;
  gunicorn runs 2 workers. This is assessment-scale capacity.

## Testing and verification gaps

- **No automated browser E2E yet.** Playwright is not installed in
  the build environment; task 079 was verified with a documented
  manual-equivalent procedure (live API + production preview +
  bundle checks, `docs/E2E_EVIDENCE.md`). Pixel-level behavior —
  tile rendering, marker clicks, slider smoothness, real-device
  mobile layout — still needs a real-browser pass before the Loom
  recording.
- **Frontend tests: node scripts + one component suite.** Pure
  logic regressions (timezone formatting F03, stale-plan
  detection F12, search-result guarding F13, heatmap aggregation
  F14) are covered by plain Node test scripts in
  `frontend/tests/`. Since R5 there is also a vitest + jsdom +
  Testing Library suite with mounted `PlaceInput` tests
  (deferred responses: select/empty/error/Escape/blur). There is
  still no Playwright/real-browser automation; jsdom is not a
  real browser. Since T3 there are also mounted `RouteMap`
  selection-ordering tests with mocked Leaflet layers — they
  prove the component calls `bringToFront` on selection change,
  not real Canvas hit-testing. Backend logic is covered by 267
  pytest tests.
- Provider behavior is tested with fixtures/mocks plus live
  spot-checks; live weather values are time-dependent and cannot
  be regression-tested deterministically.
- The hosted deployment (tasks 087/088/090) is live and verified
  2026-12-05 on Vercel Hobby
  (https://spotter-weather-routing-rho.vercel.app). Vercel limits
  apply: ephemeral `/tmp` SQLite per instance (stateless flow),
  `maxDuration: 60` as configured for this project in
  `vercel.json` (a project setting, not a universal Hobby-plan
  maximum — platform limits vary by runtime/plan), cold starts
  after idle. The real-browser pass above is still owed.
- **No real-phone test has been run.** Mobile layout (stacked
  column, 55svh map) is verified by CSS/code inspection only.
- **Geocoding rate control is per-instance (F07/D19, R3/D22, still unresolved after D23).**
  Explicit search + caching + a per-attempt limiter (retries
  included) bound each serverless instance's Nominatim traffic,
  but instances do not share memory, so a global 1 request/second
  aggregate across instances is not enforced. Assessment-scale
  traffic makes this acceptable; it is not claimed solved.
- **Three alternatives are provider-dependent** (see
  `docs/E2E_EVIDENCE.md`): one live short trip (Dallas→Fort
  Worth, 2026-12-05) returned 3 genuine routes; live long trips
  return 1–2 routes (ORS alternatives cap ~100 km; OSRM
  best-effort) with honest warnings. Three routes are never
  fabricated to fill the count.
- **Budgets are enforced, not unlimited:** one plan request has a
  50 s end-to-end deadline (2 s reserve, D17) with total
  per-attempt transport deadlines (R2/D22) and a 4,000,000-byte
  response budget (D18); trips that exceed them fail loudly with a
  structured error instead of silently dropping checkpoints.

## Product scope

- No user accounts, payments, fleet management, saved trips, or
  notifications (out of assessment scope).
- Single origin→destination trips only; no multi-stop routes,
  rest-break planning, or departure-time optimization (the 0–48 h
  slider explores weather, it does not re-plan).
- Departure-time choice is manual: if all routes are ineligible,
  the app says to postpone/replan but does not search for a safer
  departure hour automatically.
