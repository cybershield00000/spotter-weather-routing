# QA Review — Phase 8 independent review (task 080)

This is a historical review with subsequent corrections. Counts and
limitations in each correction describe that stage; current release
checks belong in [E2E_EVIDENCE.md](E2E_EVIDENCE.md) and the submitted
commit's CI run.

Reviewed 2026-12-05 as a hiring engineer reading the code cold:
frontend (React/TS/Leaflet) + backend test coverage for tasks 075-078.
Severity scale: Critical / High / Medium / Low. Critical and High
findings were fixed before commit; Medium items fixed or documented.

> **Correction (2026-12-05, post-audit):** this review's "no
> Critical/High findings" conclusion was **wrong**. An independent
> technical audit of commit `a330a5e` (findings F01–F16) proved
> counterexamples this review missed — most seriously a missing
> precipitation component becoming 0/Low (F01), pre-decision
> rounding flipping classifications and rankings (F02), times
> rendered in the device timezone instead of the trip timezone
> (F03), and Unknown forecast hours indistinguishable from Low on
> the heatmap (F11). All F01–F16 findings were then addressed in
> Batches A–C with regression tests (see the second/third
> corrections below for what later reviews still found partial);
> see the audit-fix summary in
> `docs/DELIVERY.md` and decisions D16–D21 in `docs/DECISIONS.md`.
> The original text below is kept for history and should be read
> with this correction. Recorded totals at that stage: **229 backend pytest
> tests**, frontend node test scripts (`npm test`), Ruff/oxlint
> clean, production build green, CI green on main.
>
> **Second correction (2026-12-05, re-audit of `e2dcf2f`):** an
> independent re-audit then closed 11 of F01–F16 and proved 5
> partial (F06 tail-discarding dedupe, F07 retries bypassing the
> rate limiter, F08 scalar timeout ≠ total deadline, F13 search
> states/Escape, F16 overstated claims), plus malformed-weather
> robustness gaps. Those are fixed as R1–R6 (decision D22) with
> regression tests that fail on `e2dcf2f`
> (`backend/tests/test_reaudit_fixes.py`,
> `frontend/tests/place-input.test.tsx`). Recorded totals at that stage: **251
> backend pytest tests**, frontend node scripts + vitest
> component tests, Ruff/oxlint clean, production build green.
> Still not claimed: real-phone verification, cross-instance
> geocoder rate coordination, three routes on long trips.
>
> **Third correction (2026-12-05, review of `303b72b`):** a third
> independent review verified the R1–R6 fixes in their original
> cases and proved three remaining gaps: dedupe resampling could
> erase a 0.75 mi detour apex (T2), deadline cancellation arrived
> late for slow headers (0.77 s) and slow gzip (0.55 s) against a
> 0.30 s budget (T1), and selected-route marker priority did not
> follow selection changes (T3). Those are fixed as T1–T3
> (decision D23) with regression tests that fail on `303b72b`
> (`backend/tests/test_followup_303b72b.py`,
> `frontend/tests/route-map.test.tsx`). Recorded totals at that stage: **267
> backend pytest tests**, frontend node scripts + 8 vitest
> component tests, Ruff/oxlint clean, production build green.
> The initial T3 checks mocked Leaflet in jsdom. A later independent
> desktop review of `ed8fb6c` verified real shared-endpoint clicks
> after A→B→C→A selection. A physical-phone pass remains pending.
> D24 subsequently changes deployed geocoding policy; D25 adds
> bounded via-point requests. Neither guarantees three routes for
> every trip or unlimited provider capacity.

## Findings

### Critical / High
- None found *(superseded — see correction above)*. No secrets in frontend code or bundle (verified by
  grep), no risk computation in the frontend (backend-only per
  ARCHITECTURE.md), no fabricated routes/weather (shortfalls surface
  as warnings + Unknown checkpoints).

### Medium (fixed)
1. **Place autocomplete keyboard trap** (`PlaceInput.tsx`): the
   candidate list closed on input blur after 150 ms, racing keyboard
   users tabbing to a candidate. Fixed: the list now stays open while
   focus remains inside the component (`relatedTarget` containment).
2. **Misleading "Partial data" heading** (`App.tsx`): the banner
   appeared whenever any warning existed (e.g. the ETA-estimate note)
   even at 100% weather coverage. Fixed: heading is "Partial data"
   only when coverage < 100%, otherwise "Data notes".

### Medium (accepted, documented)
3. **Checkpoint marker volume** (`RouteMap.tsx`): checkpoints for all
   routes are rendered (selected route larger). Worst case is the
   backend cap of 500 checkpoints/route. Mitigated by Leaflet's
   canvas renderer (`preferCanvas`) and component memoization; the
   map is created once and layers update in place (task 074).
4. **Heatmap redraw timing** (`HeatmapLayer.tsx`): the canvas redraws
   on `moveend`/`zoomend` and on data changes, not continuously
   during pan. This is the standard tradeoff for canvas heat layers
   and keeps panning smooth; blobs re-align when the pan ends.

### Low (noted, not blocking)
5. **Past departure times** are not blocked client-side. The backend
   still plans the trip; checkpoints outside the forecast range come
   back Unknown and the route is ineligible — honest behavior, but a
   future UX pass could warn earlier.
6. **No frontend unit tests** (Vitest not set up). Frontend behavior
   is covered by TypeScript strict build + oxlint + the task-079
   manual-equivalent E2E verification (docs/E2E_EVIDENCE.md). A real
   browser E2E (Playwright) is still recommended before the Loom
   recording.
7. **API base URL** defaults to `http://localhost:8000`; production
   builds must set `VITE_API_BASE_URL` (Phase 9 deployment concern).

## Test coverage verification (tasks 075-078)

- **075 Risk boundaries — covered.** `tests/test_risk.py` parametrizes
  the exact official sets: wind 24.99/25/34.99/35/44.99/45/54.99/55,
  rain 0.09/0.10/0.25/0.50/1.00/1.01, snow 0.49/0.50/1.00/2.00/3.00/3.01,
  load 30000/30001/40000/40001, plus no-rounding, combined, and
  missing-value cases.
- **076 Checkpoints & timing — covered.** `tests/test_weather.py`:
  110 mi @ 25 mi sampling, exact-multiple no-duplicate destination,
  on-geometry interpolation, monotonic ETAs, provider-time ETAs,
  midnight crossing, DST-aware naive-departure interpretation,
  timezone never shifts weather matching.
- **077 Recommendation — covered.** `tests/test_recommendation.py`:
  Severe-miles priority over speed, High-miles tie-break, average-risk
  tie-break, travel-time tie-break, No Travel ineligibility,
  all-ineligible → no recommendation, incomplete-data ineligibility,
  data-derived explanations.
- **078 Provider failures — covered, gaps filled.**
  `tests/test_planning.py` (timeout, 429 + the then-capped Retry-After policy, auth,
  transient 503 retry, non-transient no-retry, structured 500) and
  `tests/test_weather.py` (weather 429, connection failure → Unknown).
  Added `tests/test_provider_failures.py` (4 tests) for the genuine
  gaps: routing/geocoding malformed JSON and routing connection
  errors, malformed geocode candidates skipped.

Backend total after Phase 8: **154 pytest tests passing, ruff clean.**
Frontend: `tsc` + Vite production build passing, oxlint clean.

*(Post-audit update: 229 backend tests after Batches A–C, plus
frontend node test scripts for timezone formatting, stale-plan
detection, search-result guarding, and heatmap aggregation —
`npm test` in `frontend/`, also run in CI. A real-browser pass is
still owed before the Loom recording; no real-phone test has been
run.)*
