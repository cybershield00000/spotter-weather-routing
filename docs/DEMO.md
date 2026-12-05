# Demo Scenarios — RouteShield

Repeatable demo trips using **live** providers (OSRM routing,
Nominatim geocoding, Open-Meteo weather). Weather and route counts
vary by run — that is expected; the checks below verify internal
consistency, not fixed weather values. No synthetic data is used in
Live Mode.

Before demoing: start the backend and frontend (README "Run
locally") or open the hosted app, and confirm the header shows
"Backend: connected" (on free hosting the first load may take ~1
minute while the backend wakes — the UI says so).

## Scenario A — Main demo: Dallas, TX → Denver, CO

Verified live 2026-12-05 (docs/E2E_EVIDENCE.md).

Inputs:
- Origin: `Dallas, TX` (pick from autocomplete)
- Destination: `Denver, CO`
- Departure: next morning, e.g. 08:00, Time Zone `America/Chicago`
- Load: `20000` lb
- Checkpoint Interval: `50 mi`

What to show:
1. **Autocomplete disambiguation** — typing "Dallas" offers
   candidates with city/state/country; pick Dallas, Texas.
2. **Route cards** — expect 2 real routes (OSRM alternatives are
   best-effort; the warning banner says so honestly). Each card
   shows distance, duration, arrival, risk miles, average risk,
   coverage, eligibility.
3. **Recommendation** — the "Recommended" badge plus the
   data-derived reason (in the verified run, the longer route won
   on lower average risk after Severe/High ties — a good talking
   point: *shortest ≠ safest*).
4. **Map** — identity-colored route lines; click a line/card to
   select; dashed = recommended-but-unselected.
5. **Checkpoint popup** — click a marker: ETA, distance, wind/rain/
   snow, load, risk level, and the exact reasons that fired.
6. **Heatmap + slider** — drag 0→48 h; heatmap updates locally
   with no new API calls; point out the note that the
   recommendation does not change with the slider.
7. **Risk-miles sanity** — card values sum to each route's
   distance; coverage shows 100% when forecasts are complete.

## Scenario B — Short trip: Dallas, TX → Houston, TX

Verified live 2026-12-05.

Inputs: departure 08:00 `America/Chicago`, load `25000` lb,
interval `25 mi`.

What to show:
- A single returned route is handled honestly ("1 distinct route;
  3 requested. No routes were fabricated.").
- 11 checkpoints (0, 25, …, ~238 mi); monotonic ETAs ending at the
  arrival time.
- Gusts appear in checkpoint weather but never drive the risk
  level — only sustained wind does (per the official rules).

## Scenario C — Tie-break by travel time: Los Angeles, CA → San Francisco, CA

Verified live 2026-12-05.

Inputs: departure 08:00 `America/Los_Angeles`, load `45000` lb,
interval `50 mi`.

What to show:
- Two routes; when Severe miles, High miles, and average risk all
  tie, the lexicographic ranking falls through to **shortest
  travel time** (step 4 of the official order).
- With a 45,000 lb load on a calm day, load rules correctly do
  *not* fire below 35 mph wind — the load only matters inside the
  official wind bands.

## Scenario D — Load-rule sensitivity (same trip, two loads)

Run Scenario A twice: once with load `20000`, once with `45000`.

- On a calm forecast the results are identical — say so plainly:
  load rules only bite when wind reaches 35–55 mph.
- If any checkpoint wind is in 35–<45 mph, the 45,000 lb run
  elevates those checkpoints to Severe; in 45–<55 mph, to No
  Travel (route becomes ineligible). The checkpoint popup reasons
  cite the exact rule and threshold.
- The deterministic boundary behavior (30,000 vs 30,001 lb;
  40,000 vs 40,001 lb) is proven by unit tests
  (`backend/tests/test_risk.py`), not by hoping for windy weather
  on demo day — show the test names if asked.

## Scenario E — Failure honesty (optional, if time permits)

- Set the checkpoint interval to `10 mi` on a very long trip
  (e.g. Seattle, WA → Miami, FL): the API returns a clear
  `too_many_checkpoints` error asking for a larger interval —
  checkpoints are never silently reduced.
- Departure far in the past (e.g. last week): checkpoints come
  back Unknown, coverage drops, and no route is recommended as
  safe — missing data is never treated as Low risk.

## Demo-day checklist

- [ ] Backend health green ("Backend: connected"); if hosted,
      wake it ~2 minutes before presenting.
- [ ] Browser zoom at 100%; map tiles loading.
- [ ] One full Scenario A run completed before recording.
- [ ] Know the two honest caveats by heart: OSRM car profile
      (ORS key enables truck profile) and proportional ETA
      estimates — both disclosed in the UI warnings.
