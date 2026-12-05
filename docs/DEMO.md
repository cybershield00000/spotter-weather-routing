# Demo scenarios — RouteShield

These scenarios use live routing and weather data. Counts, values and
recommendations can change between runs. Dated observations are in
[E2E_EVIDENCE.md](E2E_EVIDENCE.md); they are not expected fixtures.

Start the local app using the README or open the
[hosted app](https://spotter-weather-routing-rho.vercel.app/). Confirm
the planning service is connected and map tiles load. A slow request
may be waiting on hosting or a provider; the UI reports the observed
state rather than diagnosing the cause.

## Scenario A — Route comparison: Dallas, TX → Fort Worth, TX

An independent desktop review on 2026-12-05 observed three routes,
nine checkpoints with complete weather, and a working shared-endpoint
selection cycle. Use this as a starting scenario, not a promise of
today's route count.

Inputs:

- Origin: type Dallas, press Search or Enter, then choose Dallas, Texas.
- Destination: search and select Fort Worth, Texas.
- Departure: a future time within the available forecast window.
- Time zone: America/Chicago.
- Cargo load: 20,000 lb.
- Checkpoint interval: 25 mi.

What to show:

1. Read the actual route count and arrival-time weather coverage.
2. Compare route cards, including provider/profile and any car-route
   disclosure. An ORS truck profile is not a substitute for entering
   vehicle dimensions or legal restrictions, which this app does not model.
3. Explain the first ranking criterion that separates the winner from
   the runner-up. If all weather-risk values tie, the shorter travel
   time wins. If only one route is available, say that no alternative
   comparison is possible for that input.
4. Select A, B, C and A again if all three exist. At each selection,
   click a shared endpoint and confirm its popup identifies the selected
   route and its own arrival time.
5. Open a checkpoint and explain the wind, rain, snow, load effect and
   resulting risk. Display values are rounded; classification uses full
   precision.
6. Move the forecast slider from 0 to 48 hours and change its metric.
   Explain the displayed-hour coverage separately from arrival-time
   coverage. The recommendation does not change with the slider.
7. Change an input without replanning and show the previous-result
   warning. Replan before describing the result as current.

## Scenario B — Longer trip: Dallas, TX → Houston, TX

Use a future departure at 08:00 America/Chicago, load 20,000 lb and
50-mile checkpoints. This exercises the long-route alternatives path.
The independent review of ed8fb6c observed one 238.92-mile ORS truck
route with complete weather; a later routing change must be assessed
with a new run, not that historical count.

Show the actual alternatives, their source, any via-point or car-profile
disclosures, and the first/last checkpoint times. A missing alternative
or forecast should be reported as such.

## Scenario C — Load sensitivity

Repeat a chosen trip with 20,000 lb and 45,000 lb. Keep the departure,
locations and sampling interval the same.

- With sustained wind below 35 mph, these load rules do not change risk.
  If the outputs remain the same, explain why.
- For wind from 35 up to but below 45 mph, a load above 40,000 lb
  raises the load effect to Severe.
- For wind from 45 up to but below 55 mph, a load above 30,000 lb
  makes the load effect No Travel.
- At wind of at least 55 mph, any load is No Travel.

Live forecasts need not contain those wind bands. Use the boundary
fixtures in `backend/tests/test_risk.py` to demonstrate exact thresholds;
keep those synthetic tests separate from the live map.

## Scenario D — Incomplete data or failure

If a provider failure or missing forecast occurs, explain the observed
message, coverage and eligibility. A departure outside the available
forecast window can produce Unknown weather; choose a valid future
time again before continuing the normal demo.

The checkpoint and payload caps have deterministic test coverage.
A typical Seattle–Miami road trip is not a reliable way to exceed
500 checkpoints at 10-mile spacing, so do not promise that it will
trigger the cap during a recording. Show the relevant test if asked.

## Before recording

- Run the main scenario once and note its actual route count and
  recommendation criterion.
- Confirm the chosen timezone and departure are correct.
- Keep secrets and account settings off screen.
- Check the selected-route popup cycle and the slider.
- Use the latest CI run for the revision being demonstrated.
- Record the owner's explanation in their own voice; use
  [LOOM_SCRIPT.md](LOOM_SCRIPT.md) as an outline.
