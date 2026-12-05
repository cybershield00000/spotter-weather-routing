# Traceability Matrix — RouteShield

| # | Official requirement | Implementation (planned) | Test (planned) | Status |
|---|---|---|---|---|
| R1 | Inputs: origin, destination, departure date/time, load weight | Django validation in `planner/api/views.py` (React form Phase 7) | `tests/test_routing.py` validation cases | Backend done (Phase 3) |
| R2 | Generate 3 route options via routing API | `planner/routing/providers.py` (OSRM default, ORS when key set), normalized `Route` model | Mocked provider tests + live OSRM check 2026-12-05 (Dallas→Houston 1 route, LA→SF 2 routes; shortfall warned, never fabricated) | Done (Phase 3); 3 distinct routes depend on provider (ORS key pending, task 022) |
| R3 | Weather sampling every 10/25/50 miles by ETA | `planner/weather/checkpoints.py` (sampling/interpolation/ETA), `planner/weather/open_meteo.py` (client/conversion/matching), `planner/weather/service.py` (batching/frames/coverage), wired into `POST /api/v1/plan/` | `tests/test_weather.py` (mocked Open-Meteo fixtures) + live Open-Meteo check 2026-12-05 (Dallas +6 h: wind 6.03 mph, gusts 12.55 mph; first attempt hit a transient 429) | Done (Phase 4) |
| R4 | Risk from wind/rain/snow thresholds | `planner/risk/engine.py` pure functions, thresholds in one central place (D1) | `tests/test_risk.py` parametrized boundaries (wind 24.99/25/34.99/35/44.99/45/54.99/55; rain 0.09/0.10/0.25/0.50/1.00/1.01; snow 0.49/0.50/1.00/2.00/3.00/3.01) + combined/missing cases | Done (Phase 5) |
| R5 | Load rules (>30k, >40k, ≥55 any load) | `load_effect` in `planner/risk/engine.py`, strict ">" (D2) | Boundary tests 30000/30001/40000/40001 with relevant winds + API load-rule test | Done (Phase 5) |
| R6 | Recommend best route (Severe miles → High miles → avg risk → time) | `planner/risk/recommendation.py` lexicographic ranking; No Travel/incomplete ineligible (D3/D4); data-derived explanation | `tests/test_recommendation.py` ranking scenarios (077) + `tests/test_planning.py` API flows + live E2E (docs/E2E_EVIDENCE.md) | Done (Phase 6) |
| R7 | Map: routes, checkpoints, risk levels, ETAs, summaries | Leaflet map + route cards | Browser E2E (079) | Pending |
| R8 | Weather heatmap on trip corridor + 0–48h slider | Heatmap layer + forecast slider (49 frames) | Browser E2E (079) | Pending |
| R9 | Deliverable: GitHub repository | https://github.com/cybershield00000/spotter-weather-routing (private) | — | Done (Phases 1–2) |
| R10 | Deliverable: hosted application | Render (or equivalent free host) | Clean-browser check | Pending (needs account) |
| R11 | Deliverable: 5–10 min Loom walkthrough | Loom script + recording | — | Pending (user records) |
| R12 | Budget: ≤4 days, ≤16 work hours, $0 | TASKS.md time log | — | In progress |
