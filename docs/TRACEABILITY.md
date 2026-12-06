# Requirement traceability — RouteShield

This is the current implementation map. Dated verification results,
route counts and their revisions are recorded in
[E2E_EVIDENCE.md](E2E_EVIDENCE.md). A test or desktop observation is
not a claim of universal provider availability or real-phone coverage.

| ID | Assessment requirement | Implementation | Evidence and remaining scope |
| --- | --- | --- | --- |
| R1 | Origin, destination, departure and load inputs | `TripForm.tsx`, explicit place selection in `PlaceInput.tsx`, map/current-location confirmation in `MapLocationPicker.tsx`, validation in `planner/services/planning.py` | API validation and mounted input tests; desktop flow exercised. The owner confirmed a current-location origin and map-selected destination on an Android phone on 2026-12-06. |
| R2 | Three route options using a routing API | `planner/routing/providers.py`, bounded via-point candidates in `candidates.py`, normalized `Route` geometry, deduplication and provenance | Provider/candidate/geometry tests and dated short/long-trip counts. The target is three; shortfalls remain explicit and are not filled with duplicate routes. |
| R3 | Weather every 10/25/50 miles at estimated arrival | `planner/weather/checkpoints.py`, `open_meteo.py`, `service.py` | Sampling, time matching, units, DST, missing-data and malformed-data regressions; live provider spot-checks. |
| R4 | Wind/rain/snow risk rules | `planner/risk/engine.py` | Boundary tests in `tests/test_risk.py`; full precision through classification. Boundary interpretation is D1. |
| R5 | Load rules | `load_effect` in `planner/risk/engine.py` | Exact 30,000/30,001 and 40,000/40,001 cases, wind bands and API cases. |
| R6 | Recommendation order: Severe miles, High miles, average risk, time | `planner/risk/recommendation.py` | Ranking/eligibility tests and explanations based on the actual summaries. No Travel and incomplete-weather exclusions are D3/D4. |
| R7 | Map routes, checkpoints, risk, ETAs and summaries | `RouteMap.tsx`, `RouteCards.tsx`, route-selection and stale-result state | Component tests plus independent desktop A→B→C→A endpoint-click evidence. Owner-reported Android phone success and screenshots of the resulting plan are recorded in E2E_EVIDENCE.md (2026-12-06). |
| R8 | Corridor heatmap and 0–48-hour slider | `HeatmapLayer.tsx`, `ForecastStrip.tsx`, preloaded frames and per-hour coverage | Aggregation tests, API frame checks and desktop +48-hour interaction; the owner's phone screenshot shows +21 hours with full displayed-hour coverage. The layer is a sampled corridor visualization. |
| R9 | GitHub repository | [Repository](https://github.com/cybershield00000/spotter-weather-routing) | Repository is public; anonymous repository metadata and README access were verified on 2026-12-05. |
| R10 | Hosted application | [Vercel app](https://spotter-weather-routing-rho.vercel.app/), `vercel.json`, `api/index.py` | Live app/API checks are recorded by revision. Verify the submitted deployment after the final change. |
| R11 | 5–10-minute Loom walkthrough | [Recording outline](LOOM_SCRIPT.md) and [demo scenarios](DEMO.md) | Outline prepared. Owner's recording and an accessible Loom link remain pending. |
| R12 | At most four days and 16 work hours | `TASKS.md` records sessions and the stated budget | Session durations were not recorded, so total work hours are unknown. The calendar estimate is not a confirmed deadline. |

## Engineering evidence

[DECISIONS.md](DECISIONS.md) records the boundary and eligibility
choices, provider strategy and changes made after review.
[SECURITY.md](SECURITY.md) distinguishes current controls from the
historical Phase 9 scan.
[DELIVERY.md](DELIVERY.md) tracks final links and outstanding delivery
actions.

Earlier review findings and their counterexamples remain in the dated
history. Test counts should be read from the CI run or evidence entry
for the particular revision, rather than treated as a permanent project
property.
