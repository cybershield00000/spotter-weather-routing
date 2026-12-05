# Requirements — RouteShield (Spotter Full Stack Assessment)

Source of truth: official Spotter assessment file `fs-assessment-spotter.pdf`
("Full Stack Developer — Weather-Aware Truck Routing"), plus Spotter's email
of 2026-12-04 (Ena, Spotter AI): pass initial screening, complete the
assessment, submit GitHub + hosted app + Loom links, spend no more than
4 days and no more than 16 work hours.

## Product

Build a **React + Django** web app that helps a truck driver choose the
safest route based on **weather, load weight, and travel time**.

## User inputs

- Origin & destination
- Departure date/time
- Load weight

## Functional requirements

1. Generate **3 route options** using a routing API.
2. Sample weather every **10 / 25 / 50 miles**, using the truck's
   **estimated arrival time** at each checkpoint.
3. Calculate weather risk using the provided risk/load rules.
4. Recommend the best route, balancing **weather risk and travel time**.
5. Show all routes, checkpoints, risk levels, ETAs, and route summaries
   on a map.
6. Show a **weather heatmap along the trip corridor** with a
   **0–48 hour forecast slider**.

Third-party APIs may be used for routing, geocoding, and weather.
No routing engine needs to be built.

## Risk rules (official thresholds)

| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind | <25 mph | 25–34 | 35–44 | 45–54 | ≥55 mph |
| Rain | <0.10 in/hr | 0.10–0.25 | 0.25–0.50 | 0.50–1.00 | >1.00 |
| Snow | <0.5 in/hr | 0.5–1.0 | 1.0–2.0 | 2.0–3.0 | >3.0 |

Load rules:

- ≥55 mph wind → **No Travel** for any load
- 45–54 mph + load >30,000 lb → **No Travel**
- 35–44 mph + load >40,000 lb → **Severe**

## Route recommendation order (official)

Prefer, in this order:

1. Fewest Severe miles
2. Fewest High miles
3. Lowest average risk
4. Shortest travel time

## Deliverables

- GitHub repository
- Hosted application
- 5–10 min Loom walkthrough

## Evaluation weights (official)

- 40% — Routes, weather, risk & recommendation logic
- 40% — UI, map & heatmap smoothness and performance
- 15% — Code quality
- 5% — Documentation & walkthrough

"Prioritize correctness and clarity over extra features."

## Notes / assumptions (not from Spotter, documented as decisions)

See `docs/DECISIONS.md` for: boundary interpretation of overlapping
threshold ranges, No Travel handling in ranking, missing-data policy,
unit conversions, and provider choices.
