# Traceability Matrix — RouteShield

| # | Official requirement | Implementation (planned) | Test (planned) | Status |
|---|---|---|---|---|
| R1 | Inputs: origin, destination, departure date/time, load weight | Django validation in `planner/api/views.py` (React form Phase 7) | `tests/test_routing.py` validation cases | Backend done (Phase 3) |
| R2 | Generate 3 route options via routing API | `planner/routing/providers.py` (OSRM default, ORS when key set), normalized `Route` model; per-route provenance (`provider`/`vehicle_profile`/`timing_is_estimate`/`limitations`, F04/D20); resampled-geometry dedupe (F06); ORS error-2004 single-HGV retry (F05) | Mocked provider tests + live OSRM check 2026-12-05 (Dallas→Houston 1 route, LA→SF 2 routes; shortfall warned, never fabricated); mocked-fixture 3-alternative E2E in `tests/test_batch_b_routing.py` (no live 3-route capture yet) | Done (Phase 3; ORS key configured 2026-12-05, task 022 — live Dallas→Houston: 2 routes, ORS truck + OSRM, D15) |
| R3 | Weather sampling every 10/25/50 miles by ETA | `planner/weather/checkpoints.py` (sampling/interpolation/ETA), `planner/weather/open_meteo.py` (client/conversion/matching), `planner/weather/service.py` (batching/frames/coverage), wired into `POST /api/v1/plan/` | `tests/test_weather.py` (mocked Open-Meteo fixtures) + live Open-Meteo check 2026-12-05 (Dallas +6 h: wind 6.03 mph, gusts 12.55 mph; first attempt hit a transient 429) | Done (Phase 4) |
| R4 | Risk from wind/rain/snow thresholds | `planner/risk/engine.py` pure functions, thresholds in one central place (D1) | `tests/test_risk.py` parametrized boundaries (wind 24.99/25/34.99/35/44.99/45/54.99/55; rain 0.09/0.10/0.25/0.50/1.00/1.01; snow 0.49/0.50/1.00/2.00/3.00/3.01) + combined/missing cases | Done (Phase 5) |
| R5 | Load rules (>30k, >40k, ≥55 any load) | `load_effect` in `planner/risk/engine.py`, strict ">" (D2) | Boundary tests 30000/30001/40000/40001 with relevant winds + API load-rule test | Done (Phase 5) |
| R6 | Recommend best route (Severe miles → High miles → avg risk → time) | `planner/risk/recommendation.py` lexicographic ranking; No Travel/incomplete ineligible (D3/D4); data-derived explanation | `tests/test_recommendation.py` ranking scenarios (077) + `tests/test_planning.py` API flows + live E2E (docs/E2E_EVIDENCE.md) | Done (Phase 6) |
| R7 | Map: routes, checkpoints, risk levels, ETAs, summaries | `frontend/src/map/RouteMap.tsx` (Leaflet/OSM, identity-colored polylines, risk-colored checkpoint markers + popups with route identity/provenance), `frontend/src/components/RouteCards.tsx`, `TripForm.tsx` + `PlaceInput.tsx` (explicit place search — Enter/Search only, F07/D19); stale-result labeling bound to submitted inputs (F12/D21); viewport-bounded desktop layout + `invalidateSize()` on resize (F13) | Task-079 manual-equivalent E2E (docs/E2E_EVIDENCE.md): live Dallas→Denver plan through the real API + production preview + bundle checks; node tests for stale/search logic (`frontend/tests/`); pixel-level browser behavior not yet verified | Done (Phase 7 + Batch C; real-browser check pending) |
| R8 | Weather heatmap on trip corridor + 0–48h slider | `frontend/src/map/HeatmapLayer.tsx` (custom canvas layer, real `forecast_frames` only, metric selector wind/rain/snow/risk + legend; per-location max aggregation, F14/D21; Unknown as gray "?" markers, F11), `frontend/src/components/ForecastStrip.tsx` (49-frame slider, per-frame coverage, no API calls on move, recommendation unaffected) | Task-079 manual-equivalent E2E (49 frames verified live; slider is local state only); aggregation invariance node test (`frontend/tests/heatmap-aggregate.test.mjs`) | Done (Phase 7 + Batch C; real-browser check pending) |
| R9 | Deliverable: GitHub repository | https://github.com/cybershield00000/spotter-weather-routing (private) | — | Done (Phases 1–2; Phase 9–10 commits pushed 2026-12-05) |
| R10 | Deliverable: hosted application | Vercel Hobby live: https://spotter-weather-routing-rho.vercel.app (Django serverless + static frontend, same origin); Render Blueprint kept as alternative (D13, blocked by card requirement) | Live browser check 2026-12-05: app loads, health ok, Dallas→Houston plan verified | Done (tasks 087/088/090, 2026-12-05) |
| R11 | Deliverable: 5–10 min Loom walkthrough | `docs/LOOM_SCRIPT.md` (~8 min timed script) + owner recording | — | Script done (task 096); recording pending owner |
| R12 | Budget: ≤4 days, ≤16 work hours, $0 | TASKS.md time log (9 sessions, all 2026-12-05) | — | In progress (within budget so far; $0 spent) |

Phase 9–10 additions: security review + clean repo/history secret
scan (`docs/SECURITY.md`, tasks 081–082), production hardening
(D14), `docs/ALGORITHMS.md` (092), `docs/LIMITATIONS.md` (094),
`docs/DEMO.md` (095), `docs/INTERVIEW.md` (097),
`docs/DELIVERY.md` (099). Task 098 clean-room restart test
passed 2026-12-05 with owner approval; task 100 submission
requires explicit owner approval.

Post-delivery audit fixes (F01–F16, Batches A–C, 2026-12-05):
decision precision + missing-data semantics (D16), end-to-end
deadline + Retry-After (D17), normalized payload + byte budget
(D18), explicit geocode search (D19), per-route provenance (D20),
stale-result/layout/heatmap/HTTP-error rules (D21). Independent
re-audit of `e2dcf2f` (11 closed, 5 partial) followed by R1–R6
fixes (D22): complete symmetric dedupe, per-attempt geocoder
rate gate, total transport deadline, explicit search states +
component tests, weather-data normalization, docs alignment.
Live 3-route demonstration (Dallas→Fort Worth, 2 ORS HGV + 1
disclosed OSRM car) recorded in `docs/E2E_EVIDENCE.md`.
Third review of `303b72b` (T1–T3: total cancellation incl.
headers/compressed bodies, original-geometry dedupe, Leaflet
selection ordering) fixed under D23.
Per-finding evidence table: `docs/DELIVERY.md`. Current totals:
268 backend pytest tests + frontend node/vitest tests, CI green
on main. Still owed before submission: real-phone pass (desktop
real-browser pass done by independent review 2026-12-05), Loom
recording (owner), assessor repo access (owner).
