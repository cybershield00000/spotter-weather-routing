# Algorithms — RouteShield

How the numbers are computed, end to end. Official Spotter rules are
marked **[Spotter]**; implementation decisions are marked
**[Decision Dn]** and cross-reference `docs/DECISIONS.md`.
All risk thresholds live in exactly one place:
`backend/planner/risk/engine.py`.

Internal units everywhere **[Decision D6]**: wind mph, rain in/hr,
snow in/hr, load lb, distance miles, time UTC.

## 1. Route normalization and cumulative distance

Provider geometry arrives as GeoJSON `[lon, lat]` pairs and is
converted to `(lat, lon)` tuples, dropping consecutive duplicates
(`planner/routing/models.py`). Cumulative distance along the
polyline uses the haversine formula (Earth radius 3958.7613 mi),
starting at 0 and monotonically increasing. The provider's reported
total (`distance_miles`) stays authoritative; the haversine total
can differ slightly because providers measure road-network length.
Checkpoint distances are expressed in the provider's scale and
mapped to the same fraction of the haversine length **[Decision
D10]**, so checkpoints always lie exactly on the drawn geometry
while reported distances sum to the provider total.

### Route candidates and distinctness **[Decisions D23, D25]**

The target is three provider-generated routes. Native ORS/OSRM
alternatives are requested first. If they are insufficient and the
base route is at least 10 miles long, the backend can try two lateral
corridors. Each has routing points near one-third and two-thirds of
the base polyline, offset by 6% of its length, clamped to 2–18 miles.
These coordinates guide a new provider request; they are not drawn
as invented road geometry.

The optional phase permits at most four HTTP attempts, no retries,
at most four seconds per attempt and twelve seconds in total. It
retains at least twelve seconds of usable parent budget for weather.
ORS HGV candidates use a 350 m snap radius; OSRM fallback candidates
use 5 km. A candidate must have valid finite geometry, start and end
within one mile of the base route's corresponding endpoints, and be no longer than
1.35 times the base distance or 1.5 times its duration. Accepted
routes identify via-point routing and the absence of stop time.

Deduplication compares both directions against the original
polylines. It keeps original vertices and densifies to gaps of at
most 0.1 mile. A 0.45-mile sample threshold leaves a 0.05-mile
sampling margin against the 0.5-mile tolerance in the equirectangular
comparison plane. This handles vertex density and short detour apexes;
it is not a global geodesic-error guarantee.

Optional via-point candidates also undergo a one-way containment
check against each accepted route. If the candidate contains that
route's entire corridor within the same original-geometry bound,
it is rejected regardless of its reported mileage. This prevents
same-road backtracking or an out-and-back spur from counting as a
new corridor. The native-route deduplication rule is unchanged.
Too few valid distinct candidates produces a smaller result with a
warning, not a duplicate or fabricated route.

## 2. Checkpoint sampling **[Spotter: every 10/25/50 miles]**

`checkpoint_distances(total, interval)` (`planner/weather/checkpoints.py`):

- Always includes 0 (origin) and `total` (destination).
- Steps by the chosen interval; if `total` is an exact multiple of
  the interval, the destination is not duplicated
  (epsilon 1e-6 mi).
- Example: 110 mi at 25 mi → `[0, 25, 50, 75, 100, 110]`.

Each checkpoint's coordinates are linearly interpolated inside the
geometry segment that contains its cumulative distance. This follows
the returned polyline rather than reconstructing the road between
provider vertices; no universal geographic error bound is claimed.
Cap: 500 checkpoints per route **[Decision D12]** —
exceeding it is an explicit error, never a silent reduction.

## 3. ETA model

Each checkpoint needs the truck's estimated arrival time, because
weather must be sampled *when the truck gets there*, not at request
time **[Spotter]**.

- If the provider supplies per-point elapsed times, they are
  interpolated by distance.
- Otherwise (both current providers), elapsed time is estimated
  proportionally to cumulative distance:
  `elapsed(d) = duration × d / total_distance`, flagged
  `timing_is_estimate: true` in every response **[Decision D7]**.
- ETAs are `departure + elapsed`, monotonic by construction, and
  the last checkpoint's ETA equals the route arrival time.
- All computation is in UTC. A naive `departure_at` is interpreted
  in the user-chosen IANA `departure_timezone` (UTC if none — never
  the server zone, never assumed from the origin city); `*_local`
  fields are display renderings only, so the display zone can never
  shift which forecast hour is matched **[Decision D9]**.

## 4. Weather fetching and unit conversion

Open-Meteo hourly variables: `wind_speed_10m`, `wind_gusts_10m`,
`rain`, `showers`, `snowfall`, `weather_code` **[Decision D8]**.
Only `wind_speed_10m` drives the official rules; gusts are
display-only.

Conversion is driven by the response's `hourly_units`, never
assumed:

| Variable | Provider unit | Conversion to internal |
|---|---|---|
| Wind / gusts | km/h | ÷ 1.609344 → mph (m/s, knots also handled) |
| Rain / showers | mm | ÷ 25.4 → in |
| Snowfall | cm | ÷ 2.54 → in |

Unknown units yield Unknown, never a guess. Rain rate =
`rain + showers`: in Open-Meteo these are disjoint preceding-hour
accumulations (their sum plus snow water equivalent equals total
`precipitation`), so adding them does not double count. `snowfall`
is the hourly new-snow amount — not ground depth, not water
equivalent — and is never folded into the rain rate.

Requests are deduplicated by coordinates rounded to 4 decimals
(~11 m), chunked to ≤100 locations, cached 15 minutes, and span
all checkpoint ETAs plus the 0–48 h frame window (±1 h padding).

## 5. Matching weather to an ETA

Open-Meteo stamps have two different semantics, handled separately:

- **Instantaneous** (`wind_speed_10m`, `wind_gusts_10m`,
  `weather_code`): wind/gusts are linearly interpolated between
  adjacent hours; `weather_code` takes the nearest hour (ties to
  the later hour).
- **Preceding-hour accumulations** (`rain`, `showers`, `snowfall`):
  the value stamped `T` covers `(T−1h, T]`, so an ETA of 14:30
  matches the accumulation stamped 15:00 (first stamp ≥ ETA).

A checkpoint's weather is returned only when wind, rain, **and**
snow are all known; otherwise the checkpoint is **Unknown** (null),
never 0 **[Decision D4]**.

## 6. Risk classification **[Spotter thresholds]**

Levels: `LOW=0, MODERATE=1, HIGH=2, SEVERE=3, NO_TRAVEL=4`.
Unknown is deliberately *not* a level — it is `None`, so it can
never compare equal to Low **[Decision D4]**.

Boundary interpretation **[Decision D1]**: lower bound inclusive,
upper bound exclusive, except the top of Severe which is inclusive
before No Travel. Values are never rounded before classification.

| Factor | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind (mph) | <25 | 25–<35 | 35–<45 | 45–<55 | ≥55 |
| Rain (in/hr) | <0.10 | 0.10–<0.25 | 0.25–<0.50 | 0.50–≤1.00 | >1.00 |
| Snow (in/hr) | <0.5 | 0.5–<1.0 | 1.0–<2.0 | 2.0–≤3.0 | >3.0 |

Load rules, applied literally with strict `>` **[Decision D2]**:

- Wind ≥55 mph → No Travel for any load.
- 45 ≤ wind <55 **and** load >30,000 lb → No Travel.
  (Exactly 30,000 lb does *not* trigger.)
- 35 ≤ wind <45 **and** load >40,000 lb → Severe.
  (Exactly 40,000 lb does *not* trigger.)

Checkpoint risk = **max(wind, rain, snow, load effect)** — good
conditions in one factor never mask a severe factor. The engine
returns the level plus human-readable reasons generated from the
rules that actually fired, including the values (e.g. "Wind 48.00
mph with load 35,000 lb (> 30,000 lb) is No Travel under the load
rules."). Missing/invalid wind, rain, or snow → Unknown.

Worked example: wind 38 mph, rain 0.05 in/hr, snow 0, load
42,000 lb → wind band High, load rule fires (35–45 band +
>40,000 lb) → **Severe**. Same weather at 40,000 lb exactly →
load rule does not fire → **High**.

## 7. Risk miles and average risk

The route is split into segments between consecutive checkpoints.
Each segment takes the **higher risk of its two endpoints**
(precautionary) **[Decision D5]**; if either endpoint is Unknown,
the segment is Unknown. Category miles (low/moderate/high/severe/
no_travel/unknown) sum to the route length within rounding. These
are sample-based estimates, not continuous measurements — between
two checkpoints 50 miles apart, risk is interpolated by this
endpoint rule, not observed.

Average risk is distance-weighted over **known** miles only
**[Decision D11]**:

```
average_risk = Σ(segment_miles × score) / known_miles
```

It is always shipped with `average_risk_known_miles` and
`average_risk_coverage_ratio`, and is null when no miles are known.
Dividing by total miles would silently treat Unknown as Low —
exactly what D4 forbids. (Distance weighting, not per-checkpoint
averaging, because the final segment is usually shorter.)

## 8. Recommendation: lexicographic ranking **[Spotter order]**

Eligibility first **[Decisions D3/D4]**: a route is eligible for a
safe recommendation only if (a) no checkpoint is No Travel and
(b) weather coverage is complete (no Unknown checkpoints). The
official ranking does not say where No Travel sits; treating a
No Travel route as recommendable would contradict the rule's
meaning, so ineligible routes are excluded and, if *all* routes are
ineligible, the API recommends nothing and says to postpone/replan.

Eligible routes are ranked lexicographically (ascending = better),
with no weighted-score substitution:

1. Fewest **Severe miles**
2. Fewest **High miles**
3. Lowest **average risk**
4. Shortest **travel time**

Exact ties keep provider order (stable sort). The explanation uses the
same unrounded summaries as ranking and names the first differing
criterion between the winner and runner-up. A single eligible route
and an exact tie have separate explanations. Rounded values are for
display only; small differences must not be described as equal merely
because their displayed values match.

## 9. Forecast frames and the heatmap (display only)

The API returns 49 hourly frames (0–48 h from the departure hour,
UTC). Each frame carries every checkpoint's weather and risk *at
that hour*, using the same matching rules as §5. The frontend
slider re-renders these preloaded frames locally — zero API calls
on slider moves — and **never changes the recommendation**, which
is based solely on ETA-matched checkpoint risk.

The heatmap is a custom canvas layer fed by forecast values aligned
with `forecast_locations` (`frontend/src/map/HeatmapLayer.tsx`).
Intensity is normalized against the assessment thresholds (wind
55 mph, rain 1.0 in/hr, snow 3.0 in/hr, risk score 4). Values at
shared locations are aggregated with a maximum before drawing, so
duplicating or reordering routes does not strengthen a weather signal.
Known values draw radial gradients; missing values draw a gray marker
with a question mark. Unknown is not converted to zero.

The blend between nearby samples is a visual estimate along the trip
corridors, not a full-area forecast or a new weather measurement.
Every frame reports known/total coverage for its displayed hour,
separately from the coverage at checkpoint arrival times.

## 10. Failure behavior (summary)

- Provider timeouts/429/5xx: at most two retries for transient failures,
  within the remaining request budget. `Retry-After` is respected;
  a required delay that cannot fit ends the attempt instead of
  triggering an early retry **[Decision D17]**.
- Routing/geocoding failures return structured errors; a plan-stage
  deadline exhaustion can return 504. Status/code details are in
  `docs/API.md`.
- Weather batch or point failures preserve usable forecasts from other
  batches/points and mark only missing or invalid values Unknown, with
  coverage and warnings. A route with incomplete weather is ineligible.
- Each plan has a 50-second application budget (including a two-second
  response reserve) and a 4,000,000-byte response limit. The transport
  scope and connect/TLS limitation are documented in `docs/LIMITATIONS.md`.
- Fewer than 3 routes from the provider → actual count + warning;
  routes are never fabricated.
