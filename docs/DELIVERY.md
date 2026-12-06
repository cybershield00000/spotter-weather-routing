# Delivery — RouteShield

Spotter AI Full Stack Developer technical assessment. Updated
2026-12-06. Implementation notes describe this revision; test and
hosting observations apply only to the revision recorded with them.
The audit and task sections below preserve earlier engineering history.

## Delivery table

| Item | State | Detail |
| --- | --- | --- |
| Repository | Public; access verified | [GitHub](https://github.com/cybershield00000/spotter-weather-routing) is readable without signing in; no reviewer invitation is required. Anonymous access was verified on 2026-12-05. |
| Hosted app/API | `b878e12` verified | [Vercel deployment](https://vercel.com/anas-project1/spotter-weather-routing/NAU8baZ9YtjEUGbeZ52U8w7La9kY) completed successfully. Served assets match the production build; health, an actionable no-route response and a live desktop map-selected plan were checked. [App](https://spotter-weather-routing-rho.vercel.app) and [evidence](E2E_EVIDENCE.md). |
| Code commit and CI | `22f1f08`, merged as `b878e12` | [PR #2](https://github.com/cybershield00000/spotter-weather-routing/pull/2); [push CI](https://github.com/cybershield00000/spotter-weather-routing/actions/runs/47624865637), [PR CI](https://github.com/cybershield00000/spotter-weather-routing/actions/runs/47624887601) and [main CI on the merge commit](https://github.com/cybershield00000/spotter-weather-routing/actions/runs/47624971895) passed. Tested tree: `207366115f41d540fa25da6c6f693c68be772f98`. |
| Automated checks | Passed on the map/location feature tree | 340 backend tests; 41 frontend utility checks and 40 component tests across seven files; Django system checks, Ruff, frontend lint, TypeScript and production build passed. Scope and test warnings are in the evidence. |
| Live integration | Map-selected plan verified on 2026-12-06 | Dallas-area to Fort Worth-area coordinates returned two ORS HGV routes with 6/6 weather coverage; the UI disclosed the shortfall. Checkpoint, slider, keyboard map-center staging and cancellation were exercised. [E2E_EVIDENCE.md](E2E_EVIDENCE.md) records the exact inputs and scope. |
| Fresh installation | Verified for `d26ca0a` | Empty Python/frontend dependency directories were installed and checked against the exact tree deployed as `d26ca0a`. GitHub CI separately checked out and installed that commit. The older fresh-clone result at `1467e40` remains historical below. |
| Physical-phone check | Basic flow confirmed by owner, 2026-12-06 | The owner tested on their Android phone. Four reviewed screenshots show current-location/map-point inputs, a successful three-route plan and the map/heatmap interface. The reviewer did not operate the phone; [evidence](E2E_EVIDENCE.md) records the scope. |
| Loom | Pending owner recording | [Outline](LOOM_SCRIPT.md) is ready. Record 5–10 minutes in the owner's voice and verify the final link's access. |
| Total work time | Unknown | Sessions have dates but no durations. The log cannot establish compliance with the 16-hour work limit; the calendar deadline also needs the original assessment message. |
| Operating cost | Not established by this report | Hosting and provider plans, quotas and account terms determine cost. No fixed zero-cost guarantee is made. |
| Submission | Pending | Repository access and deployment evidence are available; add the accessible Loom link before sending the assessment. |

## What is implemented

The Django/DRF pipeline validates inputs, resolves places, requests
real route candidates, samples checkpoints every 10/25/50 miles,
estimates arrival times, matches Open-Meteo forecasts, classifies
risk and ranks eligible routes. Missing weather stays Unknown.
Provider errors, retry limits, time budgets and response-size limits
are explicit; they are not evidence of unlimited service capacity.

With a server key, HeiGIT Pelias handles place search. Public
Nominatim remains an option for local single-process use and is
blocked on Vercel; see D24 and [deployment](VERCEL_DEPLOY.md).
Routing tries native alternatives and then bounded via-point
candidates when needed (D25). Every accepted geometry comes from
ORS or OSRM and identifies its truck or car profile.

React displays the form, distinct route cards, selection-aware Leaflet
layers, checkpoint popups and a corridor heatmap. The preloaded
0–48-hour frames change displayed weather, while the recommendation
continues to use checkpoint arrival-time weather. Previous results
are labeled after inputs change. The short recommendation names the
actual deciding criterion or explains why comparison is unavailable.

### Map and current location — 2026-12-06

Either endpoint can be staged on the main map or obtained from a
one-shot browser location request, then explicitly confirmed or
cancelled. Keyboard panning and **Use map center** provide another
selection path. Confirmed coordinates use the existing planning API
and mark prior results stale; no reverse geocoding or continuous
location tracking is added. Date/time inputs use left-to-right
presentation. Recognized unroutable-point and disconnected-route
failures have distinct, actionable API errors.

The feature's independent automated checks, successful CI, deployed
asset match, API observations and live desktop map flow are recorded
above. The owner subsequently confirmed the basic current-location
and planning flow on an Android phone, supported by four reviewed
screenshots. Permission rejection, timeout and callback-race cases
remain covered by mocked component checks, not an exhaustive phone
test. The earlier `d26ca0a` results remain historical. The owner-recorded
Loom is still outstanding.

## Requirements coverage and remaining work

Use [TRACEABILITY.md](TRACEABILITY.md) for the requirement mapping.
The assessment's three-route target remains conditional on real
providers, road geometry, deduplication, detour limits and the request
budget. The new via-point strategy can add valid alternatives but
does not guarantee three for every trip. Earlier short- and long-trip
counts remain evidence of their recorded revisions, not a universal
limit or a promise about the next request.

The map/location release has matching production assets, passing
feature/main CI and a completed desktop map-selection check. Earlier
desktop and live provider checks remain dated evidence for their revisions.
The basic physical-phone/current-location flow is owner confirmed;
the owner-recorded Loom remains outstanding.
Repository access is public, with anonymous access verified on 2026-12-05.
Known transport/provider/model limits are in [LIMITATIONS.md](LIMITATIONS.md).

## Audit-fix summary (F01–F16, 2026-12-05)

An independent technical audit of commit `a330a5e` produced 16
findings; fixes were implemented in three batches with regression tests.
The later reviews below found and corrected residual gaps.
Decisions: `docs/DECISIONS.md` D16–D21.

| Finding | Fix | Evidence |
|---|---|---|
| F01 Missing precipitation component → 0/Low | Missing component ⇒ Unknown end-to-end | `tests/test_batch_a_regressions.py` |
| F02 Rounding before decisions | Full precision through classification/ranking; display-only rounding (D16) | `tests/test_batch_a_regressions.py` |
| F03 Device timezone in displays | Trip timezone passed to all formatters; tz label shown | `frontend/tests/format-timezone.test.mjs` |
| F04 Mixed truck/car profiles unlabeled | Per-route provider/profile/timing/limitations; weather-comparison wording (D20) | `tests/test_batch_b_routing.py`, cards/popups |
| F05 Three alternatives unproven; ORS fallback | Error-2004 single-HGV retry; **live 3-route demo 2026-12-05** (Dallas→Fort Worth: 2 ORS HGV + 1 disclosed OSRM car, ETA coverage 9/9); live long trips still 1–2 routes, honestly warned | `tests/test_batch_b_routing.py`, `docs/E2E_EVIDENCE.md` |
| F06 Fragile route dedupe | Original-geometry comparison (densified, vertices preserved, explicit 0.05 mi error bound); R1 fixed the discarded tail, **T2 fixed 1-mile resampling erasing detour apexes** (D23) | `tests/test_batch_b_routing.py`, `tests/test_reaudit_fixes.py`, `tests/test_followup_303b72b.py` |
| F07 Nominatim autocomplete policy | Explicit search only + cache + per-instance rate control (D19); **completed by R3** (gate applied to every attempt incl. retries) | `tests/test_batch_b_reliability.py`, `tests/test_reaudit_fixes.py`, `PlaceInput.tsx` |
| F08 Unbounded retries/deadline | 50 s monotonic deadline (2 s reserve), Retry-After honored (D17); R2 added streamed-read total deadline + plan-stage checks; **T1 added watchdog socket-shutdown cancellation covering headers + compressed bodies and explicit decompression** (D23) | `tests/test_batch_b_reliability.py`, `tests/test_reaudit_fixes.py`, `tests/test_followup_303b72b.py`, `tests/test_http_streaming_regression.py` |
| F09 Response over hosting limit | Normalized payload + 4,000,000-byte budget, loud failure (D18) | `tests/test_batch_b_payload.py` |
| F10 One failed weather batch discards all | Partial results kept; only failed locations Unknown | `tests/test_batch_b_reliability.py` |
| F11 Unknown vs Low indistinguishable | Per-frame coverage; gray "?" Unknown markers; ETA vs displayed-hour coverage labeled | Backend frames + `ForecastStrip.tsx`/`HeatmapLayer.tsx` |
| F12 Stale results unlabeled | Input-snapshot binding; "Previous result" banner/chip/popups/badge (D21) | `frontend/tests/stale-plan.test.mjs` |
| F13 Layout stretch + late search results | Viewport-bounded desktop layout, `invalidateSize()` on resize; search invalidation on blur/select/submit (D21); **completed by R5** (explicit search states, Escape invalidation, mounted component tests); **T3 added real Leaflet `bringToFront` ordering on selection change**; later independent desktop clicks verified the selected route (see T3 below) | `frontend/tests/search-guard.test.mjs`, `frontend/tests/place-input.test.tsx`, `frontend/tests/route-map.test.tsx`, CSS/code inspection — **no real-phone test** |
| F14 Heatmap order/duplication dependence | Per-location aggregation, max rule, "approximated corridor samples" wording (D21) | `frontend/tests/heatmap-aggregate.test.mjs` |
| F15 Client errors → HTTP 500 | DRF statuses preserved (400/415), explicit 413, 500 + `request_id` (D21) | `tests/test_batch_c_http_errors.py` |
| F16 Docs/evidence overstated | This summary; README/TASKS/TRACEABILITY/QA/LIMITATIONS/E2E/DECISIONS/API aligned to the deployed revision | This file set |

### Re-audit follow-up (R1–R6, 2026-12-05)

An independent re-audit of commit `e2dcf2f` closed 11 of F01–F16
and found 5 partial (F06, F07, F08, F13, F16), plus new
counterexamples. All were addressed (decision D22), each with a
regression test that fails on `e2dcf2f`:

| Finding | Fix | Evidence |
|---|---|---|
| R1 (F06) Dedupe discarded longer route's tail | Symmetric complete point-to-polyline comparison, both directions | `tests/test_reaudit_fixes.py` (late-divergence fixture, either order) |
| R3 (F07) Retries bypassed geocoder rate limit | Per-attempt gate inside the retry helper; transport-level tests | `tests/test_reaudit_fixes.py`, `tests/test_batch_b_reliability.py` |
| R2 (F08) Scalar timeout ≠ total deadline | Streamed `raw.read1` reads under an absolute per-attempt budget; plan-stage budget checks (504) | `tests/test_reaudit_fixes.py` incl. real loopback drip server |
| R5 (F13) Search states conflated; Escape didn't invalidate | idle/searching/results/selected/empty/error states; Escape invalidates | `frontend/tests/place-input.test.tsx` (mounted, deferred responses) |
| R4 Malformed weather data → 500 / false coverage | Finite non-negative normalization; optional-field degradation; per-location parse isolation | `tests/test_reaudit_fixes.py` |
| R6 Completion claims overstated | This section; counts/limits aligned across docs | This file set |

Also fixed: the desktop `.route-map` `min-height: 320px` cascade
override (now mobile-scoped). Selected-route marker click
priority at shared endpoints was only partially fixed then
(first render only); T3 below completes it.


### Third-review follow-up (T1–T3, 2026-12-05)

A third independent review of commit `303b72b` verified the
R1–R6 fixes in their original cases and proved three remaining
gaps. All were addressed (decision D23), each with regression
tests that fail on `303b72b`:

| Finding | Fix | Evidence |
|---|---|---|
| T2 (F06) 1-mile resampling erased a 0.75 mi detour apex before dedupe | Compare original polylines: densify (vertices kept, ≤0.1 mi gaps), sample tolerance = tolerance − spacing/2 (explicit bound) | `tests/test_followup_303b72b.py` (0.75 mi apex kept in either order; 0.9 mi + density/signature cases still pass) |
| T1 (F08) Cancellation late for slow headers (0.77 s) and slow gzip (0.55 s) vs 0.30 s budget | Watchdog thread `shutdown()`s the attempt's registered sockets at budget expiry (connect()-wrapper registry, SSLSocket for HTTPS) + explicit gzip/deflate decompression over per-read clock-checked reads | `tests/test_followup_303b72b.py` (all six loopback cases + HTTPS variants, elapsed < budget + 0.15 s), `tests/test_http_streaming_regression.py` |
| T3 (F13) Marker priority didn't follow selection changes (JSX sort only) | `bringToFront()` on selected route's polyline + markers in an effect on selection change | `frontend/tests/route-map.test.tsx` (mounted, mocked Leaflet layers, A→B→C→A); **verified live in a real desktop browser by the independent employer-eye review (2026-12-05): shared-endpoint clicks after A→B→C→A opened the selected route each time** — jsdom alone would not have proven Canvas hit-testing |

At the T1–T3 stage, aggregate public-Nominatim traffic across
serverless instances remained unresolved. D24 subsequently changes
the deployed provider policy; it does not claim a distributed lock.
D25 adds bounded via-point candidates after the earlier route-count
observations. Transport setup before socket registration and the
physical-phone verification gap remain documented limitations.
Loom recording and assessor access are separate delivery actions.

## Historical task status 081–100 (Phase 9–10)

These are the recorded outcomes of that stage, not fresh verification
of every later revision. Use the delivery table and dated release
evidence for the submitted version.

- 081 Security review + fixes — **Done** (`docs/SECURITY.md`)
- 082 Repo + history secret scan — **Done, clean** (`docs/SECURITY.md`)
- 083 Git history organization — **Done** (meaningful phase commits; see `git log`)
- 084 Backend production prep — **Done** (gunicorn, env prod settings, `check --deploy` clean, smoke-tested)
- 085 Frontend production prep — **Done** (`VITE_API_BASE_URL`, prod build, bundle secret-free, no SPA rewrites needed — documented)
- 086 Hosting choice — **Done** (Render free tier evaluated, D13; blocked in practice by Render's card requirement — live hosting is Vercel Hobby, see `docs/VERCEL_DEPLOY.md`)
- 087 Deploy backend — **Done 2026-12-05** — live on Vercel Hobby (Django serverless)
- 088 Deploy frontend — **Done 2026-12-05** — same Vercel deployment, https://spotter-weather-routing-rho.vercel.app
- 089 Production-issue prep — **Done** — CORS/HTTPS config, cold-start UX, timeouts; hosted-env verified live after 087/088
- 090 Final link verification — **Done 2026-12-05** — live app + health + Dallas→Houston plan verified in browser
- 091 Professional README — **Done**
- 092 Algorithm docs — **Done** (`docs/ALGORITHMS.md`)
- 093 API docs finalized — **Done** (verified against code 2026-12-05)
- 094 Known limitations — **Done** (`docs/LIMITATIONS.md`)
- 095 Demo scenario — **Done** (`docs/DEMO.md`)
- 096 Loom script — **Done** (script only; recording is the owner's)
- 097 Interview guide — **Done** (`docs/INTERVIEW.md`)
- 098 Clean-room restart test — **Done (2026-12-05)** (owner approved despite the execution-risk flag; fresh clone at `1467e40`: 164 pytest passed, ruff clean, frontend build green, health `{"status":"ok"}`, live plan Dallas→Houston HTTP 200 with a real 238.48 mi route; historical at that commit, not re-run on current HEAD)
- 099 Final delivery report — **Done** (this file)
- 100 Submission — **Not done (owner action, explicit approval required)** — steps below

Task 022 — **Done 2026-12-05**: HeiGIT verified, free ORS key set
by the owner as Vercel Production env var `ROUTING_API_KEY`
(value never in chat/git/docs). ORS base URL is
`https://api.heigit.org/openrouteservice` (old host shut down
2026-11-24); alternatives omitted over ~90 km straight-line with
OSRM supplementation (D15). Verified live: Dallas→Houston
returned 2 routes (ORS truck + OSRM), weather coverage 100%.

## Fresh-clone verification runbook

Use Python 3.12 and Node 24. Clone into a new directory and check out
the full commit under test. The example prompts for the revision so
it does not contain an invalid shell placeholder:

```bash
read -r -p "Commit SHA to verify: " review_revision
review_dir=$(mktemp -d /tmp/routeshield-review.XXXXXX)
git clone https://github.com/cybershield00000/spotter-weather-routing.git "$review_dir"
cd "$review_dir"
git checkout "$review_revision"
cp .env.example .env
```

Set a new local `DJANGO_SECRET_KEY` in this copy's `.env`. Configure
server provider keys there if testing keyed routing/geocoding; keep
secrets out of Git. From this clone's repository root:

```bash
(cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt)
(cd backend && .venv/bin/python manage.py migrate --noinput && .venv/bin/python manage.py check && .venv/bin/ruff check . && .venv/bin/python -m pytest -q)
(cd frontend && npm ci && npm run lint && npm test && npm run build)
```

Start the backend and frontend in separate terminals using the root
[README](../README.md). Check health and a future-dated live plan,
then stop the servers. Record the exact revision, dependency-install
result, tests and observed provider behavior. Keep any failed checks
in the record; a reused dependency directory is not a fresh install.
Remove the temporary clone when finished, including its local secrets.

## Remaining owner actions (in order)

1. ~~ORS key (022)~~ — **done 2026-12-05** (Vercel Production
   env var `ROUTING_API_KEY`).
2. ~~Approve and run the clean-room test (098)~~ — **done
   2026-12-05, passed** (see table above).
3. ~~Deploy (087/088)~~ — **done 2026-12-05** on Vercel Hobby:
   https://spotter-weather-routing-rho.vercel.app
4. ~~Verify hosted links (090)~~ — **done 2026-12-05**.
5. ~~Basic real-phone/current-location pass~~ — **done 2026-12-06:**
   the owner reported success on their Android phone; four screenshots
   were reviewed. The confirmed flow and its limits are recorded in
   `docs/E2E_EVIDENCE.md`.
6. **Record the Loom (096)** using `docs/LOOM_SCRIPT.md`; set
   link visibility so assessors can open it without an account.
7. ~~Grant assessor access to the GitHub repo~~ — **done 2026-12-05:**
   the repository is public and anonymous read access has been verified.
8. **Submit (100) — only on explicit owner approval:** in
   Spotter's Teamtailor question (from Ena's email of 2026-12-04),
   attach the GitHub repository link, the hosted application link,
   and the Loom link. Nothing is sent to Spotter by the agent.
   Before submitting, review Spotter's AI-use disclosure policy
   for the assessment and disclose AI assistance if asked; the
   Loom must be the owner's own explanation.
