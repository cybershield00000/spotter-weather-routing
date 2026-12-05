# Traceability Matrix — RouteShield

| # | Official requirement | Implementation (planned) | Test (planned) | Status |
|---|---|---|---|---|
| R1 | Inputs: origin, destination, departure date/time, load weight | React trip form + Django validation | API validation tests | Pending |
| R2 | Generate 3 route options via routing API | Backend routing service (provider-normalized) | Live integration test | Pending (needs API key) |
| R3 | Weather sampling every 10/25/50 miles by ETA | Checkpoint sampling engine + ETA model | Sampling/ETA unit tests | Pending |
| R4 | Risk from wind/rain/snow thresholds | Pure risk engine (central thresholds) | Boundary tests (075) | Pending |
| R5 | Load rules (>30k, >40k, ≥55 any load) | Risk engine load rules | Boundary tests 30000/30001/40000/40001 | Pending |
| R6 | Recommend best route (Severe miles → High miles → avg risk → time) | Recommendation engine, lexicographic ranking | Ranking scenario tests (077) | Pending |
| R7 | Map: routes, checkpoints, risk levels, ETAs, summaries | Leaflet map + route cards | Browser E2E (079) | Pending |
| R8 | Weather heatmap on trip corridor + 0–48h slider | Heatmap layer + forecast slider (49 frames) | Browser E2E (079) | Pending |
| R9 | Deliverable: GitHub repository | Repo owned by user | — | Pending (needs user's GitHub) |
| R10 | Deliverable: hosted application | Render (or equivalent free host) | Clean-browser check | Pending (needs account) |
| R11 | Deliverable: 5–10 min Loom walkthrough | Loom script + recording | — | Pending (user records) |
| R12 | Budget: ≤4 days, ≤16 work hours, $0 | TASKS.md time log | — | In progress |
