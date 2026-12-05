# RouteShield — Weather-Aware Truck Routing

Spotter AI Full Stack Developer technical assessment.
React + Django web app that helps a truck driver choose the safest route
based on weather, load weight, and travel time.

## Why this app exists

The shortest route is not always the safest route. A truck driver needs
to reach the destination while minimizing exposure to dangerous wind,
rain, and snow — especially with a heavy load, where high wind becomes
a rollover risk. RouteShield generates three real route options, checks
the forecast at checkpoints along each route at the truck's estimated
arrival time, scores the risk with Spotter's official thresholds and
load rules, and recommends the safest route on an interactive map with
a 0–48 hour weather heatmap.

## Scope (MVP)

In scope: trip input (origin, destination, departure, load), 3 route
options, checkpoint weather sampling (10/25/50 mi), risk engine,
recommendation, interactive map, heatmap + forecast slider.
Out of scope: user accounts, payments, fleet management.

## Definition of Done

- Code in a GitHub repository owned by the project owner
- Application hosted and working from a public URL
- Real routing/weather data in Live Mode
- Core requirements implemented (see docs/TRACEABILITY.md)
- Core tests passing
- Documentation sufficient to run the project from scratch
- Owner can explain and demo the project (Loom walkthrough)

## Run locally

(To be completed in Phase 2 — backend/frontend setup.)

## APIs used

- Routing/geocoding: TBD after provider test (task 021/022)
- Weather: Open-Meteo (free, no key)

## Docs

- `docs/REQUIREMENTS.md` — official requirements
- `docs/TRACEABILITY.md` — requirement → code → test matrix
- `docs/DECISIONS.md` — engineering decisions log
- `TASKS.md` — 100-step tracker and time log
