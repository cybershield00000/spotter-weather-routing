# Loom Walkthrough Script — RouteShield (5–10 minutes)

Recording is done by the project owner in their own voice; this
script is the guide. Target ~8 minutes. Speak naturally — the
sentences below are prompts, not a teleprompter. Record at 1080p,
browser at 100% zoom, notifications off. Open the hosted app a
couple of minutes before recording so the first request after idle
is not part of the take. Status: script ready, recording pending.

Suggested title: "RouteShield — Weather-Aware Truck Routing
(Spotter Full Stack Assessment)".

---

## 00:00–00:45 — Problem and introduction

> "Hi, I'm [name], and this is RouteShield, my submission for the
> Spotter Full Stack Developer assessment. The problem is simple:
> the shortest route is not always the safest route. A truck
> driver — especially with a heavy load — needs to avoid dangerous
> wind, rain, and snow along the way. RouteShield compares real
> route options against the weather forecast at the moment the
> truck would actually arrive at each point, scores the risk with
> Spotter's official thresholds, and recommends the safest route."

Show: the app's initial screen (empty map + form).

## 00:45–02:30 — Live application demonstration

Use Scenario A from `docs/DEMO.md` (Dallas, TX → Denver, CO).

> "Let me plan a trip. Origin Dallas, Texas — I press Search and
> pick the right Dallas from the candidates with state and country
> (search is explicit, not autocomplete, to respect the geocoder's
> usage policy). Destination Denver, Colorado. Departure tomorrow
> at 8 AM Central, load 20,000 pounds, checkpoints every 50 miles.
> Find Safest Route."

While it loads:
> "The backend is geocoding both cities, fetching real routes,
> sampling checkpoints along each route, and matching the forecast
> to my arrival time at every checkpoint."

Show: route cards appearing; point at the Recommended badge.

**Narrate the actual result — pick the branch that matches what
is on screen (read the real numbers aloud; do not assume them):**

- State the actual route count first: "We got [N] real route(s)
  back." If fewer than three: "The routing provider's alternatives
  are best-effort — the app shows the actual count and warns
  instead of inventing routes."
- State coverage: "Arrival-time weather coverage is [X]% ([known]
  of [total] checkpoints)." If incomplete: "Routes with missing
  weather are marked Unknown and are not eligible — missing data
  is never treated as safe."
- Name the first ranking field that differs between the winner
  and the runner-up (the app's "Why this recommendation?" panel
  computes it): e.g. "All eligible routes tie on Severe miles,
  High miles and average risk, so the tie-break is shortest travel
  time — Route A wins at [duration] versus [duration]." Or, when
  risk decides: "Route [X] wins on fewest Severe miles ([value]
  versus [value]) — the official order checks Severe miles first,
  then High miles, then average risk, then travel time."
- If only one route exists: "Only one route came back for this
  input, so there is no alternative-route comparison to make here;
  the app says so explicitly."
- Point at the winning card's provider/profile line: "Each card
  labels its provider and vehicle profile — [truck (driving-hgv) /
  car] — and car-profile routes carry a disclosure that truck
  restrictions were not verified for them."

## 02:30–04:00 — Weather and route analysis

> "On the map, each route has its own identity color. The
> checkpoint markers are colored by risk level, and risk is always
> labeled in text too, not just color. Let me click a checkpoint:
> arrival time, distance along the route, wind, rain, snow, my
> load, the risk level — and the exact reasons, generated from the
> rules that actually fired."

> "This is the weather heatmap along the trip corridors, and the
> 0-to-48-hour slider. All 49 hourly frames were loaded with the
> plan, so dragging the slider is instant and makes no new API
> calls. Important detail: the slider shows the forecast for the
> displayed hour — coverage for that hour is reported separately —
> while the recommendation is based on arrival-time (ETA) weather
> at each checkpoint and does not change when I drag. Unknown
> points show as gray markers with a question mark, not as Low.
> The heatmap blends between checkpoints, so it's an estimate
> along the corridors, and the UI says that."

Show: slider drag, metric switch (risk → wind), legend.

## 04:00–05:30 — Risk and recommendation engine

> "The risk engine implements Spotter's thresholds exactly: wind,
> rain, and snow bands, plus the load rules — over 30,000 pounds in
> 45-to-55 mile-per-hour wind means No Travel; over 40,000 pounds
> in 35-to-45 wind means Severe. Strictly greater-than, no rounding
> before classification. A checkpoint's risk is the maximum of its
> factors, so one severe factor is never hidden by good weather
> elsewhere."

> "Routes are compared with the official lexicographic order:
> fewest Severe miles, then fewest High miles, then lowest average
> risk, then shortest travel time. Two safety policies I documented
> as decisions: a route containing a No Travel checkpoint is never
> recommended as safe, and missing weather data means Unknown —
> never treated as Low — and also makes the route ineligible. If
> nothing is safe, the app says postpone or replan instead of
> recommending the least-bad route."

> "Segment risk uses the higher of its two endpoint checkpoints,
> and average risk is weighted by miles over known data only, so a
> partial average is never presented as a full-route average."

## 05:30–07:00 — Architecture and code structure

Show: repo tree (GitHub or editor), `docs/ARCHITECTURE.md` flow.

> "The backend is Django 5.2 with Django REST Framework. The
> planning pipeline is: validate, geocode, route, sample
> checkpoints, compute ETAs, fetch weather, score risk, rank,
> respond. All risk logic lives in one pure-Python module with the
> thresholds in a single place — the frontend never computes risk,
> it only renders backend results. Providers are normalized at the
> boundary: OSRM by default with no key, OpenRouteService truck
> profile when a key is configured, Open-Meteo for weather,
> Nominatim for geocoding. Swapping a provider doesn't touch the
> risk engine."

> "The frontend is React 19 and TypeScript with Leaflet. The map
> is created once and layers update in place, which keeps the
> slider smooth. Every engineering decision — boundary
> interpretation, missing-data policy, provider choices — is
> logged in docs/DECISIONS.md with the reasoning."

## 07:00–08:00 — Testing and deployment

Show: terminal test run (or CI green check), `docs/E2E_EVIDENCE.md`.

> "The backend has 268 pytest tests: every official threshold
> boundary, checkpoint sampling, timezone and DST handling,
> ranking tie-breaks, provider failures like timeouts and rate
> limits, plus regressions from two independent audits. Ruff,
> TypeScript, frontend node and component tests, and the
> production build are green in CI. I verified the full pipeline
> live against the real providers — the evidence file shows the
> actual runs."

> "The app is deployed live on Vercel's free Hobby plan: the
> Django backend runs as a serverless function and the React
> frontend is served from the same origin. `manage.py check
> --deploy` is clean, secrets live only in environment variables,
> and the repository history was scanned for leaked keys — clean."

(Show the live URL: https://spotter-weather-routing-rho.vercel.app
— it is deployed and verified.)

## 08:00–09:00 — Limitations and conclusion

> "Known limitations, all documented: the OpenRouteService truck
> profile is configured in production, but its alternatives are
> capped at about 100 km, so long trips combine one truck route
> with OSRM options and say so; per-point ETAs are proportional estimates and are
> flagged as such; the heatmap is a corridor estimate; free
> hosting has cold starts. I prioritized correctness and honesty
> over extra features: no fabricated routes, no fake weather, no
> silent data reduction."

> "RouteShield does what the assessment asks: three route options
> when the provider returns them, weather sampled at arrival
> times, official risk and load rules, a lexicographic
> recommendation, and an interactive map with a 48-hour heatmap.
> The code, tests, and full documentation are in the GitHub repo
> linked in my submission. Thanks for watching — I'm happy to walk
> through any part of the code in the interview."

---

## Recording checklist

- [ ] Backend awake and "Backend: connected" visible.
- [ ] Scenario A run once before recording (docs/DEMO.md).
- [ ] No secrets on screen (no `.env`, no API keys, no tokens).
- [ ] Cursor visible; click slowly enough to follow.
- [ ] End with the GitHub repo URL visible (README page).
- [ ] Upload to Loom, set visibility so assessors can open the
      link without an account, paste the link into the submission.
