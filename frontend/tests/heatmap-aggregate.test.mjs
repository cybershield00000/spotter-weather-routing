// F14 regression test: heatmap aggregation is invariant to point
// reordering and route duplication, with a documented max rule.
// Run: npm run test:heatmap
import {
  aggregateHeatmapPoints,
  sampleIntensity,
} from '../src/map/heatmapAggregate.ts'

let failures = 0
function check(condition, message) {
  if (condition) {
    console.log(`ok - ${message}`)
  } else {
    failures += 1
    console.error(`FAIL - ${message}`)
  }
}

function sample(lat, lon, score, weather = null) {
  return { lat, lon, weather, risk: { score } }
}

const routeA = [
  sample(32.7767, -96.797, 0), // shared origin, Low
  sample(31.5, -96.5, 2),
  sample(29.7604, -95.3698, 1), // shared destination
]
const routeB = [
  sample(32.7767, -96.797, 0), // same shared origin
  sample(31.9, -96.9, 3),
  sample(29.7604, -95.3698, 1), // same shared destination
]
const all = [...routeA, ...routeB]

// Reorder invariance: shuffled input -> identical aggregated output.
const shuffled = [all[4], all[0], all[5], all[2], all[1], all[3]]
check(
  JSON.stringify(aggregateHeatmapPoints(all, 'risk')) ===
    JSON.stringify(aggregateHeatmapPoints(shuffled, 'risk')),
  'reordering points does not change the aggregated heatmap',
)

// Duplication invariance: repeating a whole route changes nothing.
const duplicated = [...all, ...routeA, ...routeB]
check(
  JSON.stringify(aggregateHeatmapPoints(all, 'risk')) ===
    JSON.stringify(aggregateHeatmapPoints(duplicated, 'risk')),
  'duplicating routes does not change the aggregated heatmap',
)

// Shared locations collapse to one point each.
const aggregated = aggregateHeatmapPoints(all, 'risk')
check(aggregated.length === 4, 'shared locations are deduplicated (6 samples -> 4 points)')

// Max rule: the worst known sample wins at a shared location.
const maxCase = aggregateHeatmapPoints(
  [sample(30, -95, 1), sample(30, -95, 4), sample(30, -95, 2)],
  'risk',
)
check(
  maxCase.length === 1 && maxCase[0].value === 1,
  'max rule: score 4 at a shared location yields intensity 1',
)

// Unknown handling: known beats Unknown; all-Unknown stays Unknown.
const mixed = aggregateHeatmapPoints(
  [sample(30, -95, null), sample(30, -95, 2)],
  'risk',
)
check(mixed[0].value === 0.5, 'a known sample beats Unknown at the same location')
const allUnknown = aggregateHeatmapPoints(
  [sample(30, -95, null), sample(30, -95, null)],
  'risk',
)
check(allUnknown[0].value === null, 'all-Unknown location stays Unknown')

// Weather metrics normalize against the official thresholds.
check(
  sampleIntensity(sample(0, 0, 0, { wind_mph: 55, rain_in_hr: 0, snow_in_hr: 0 }), 'wind') === 1,
  'wind 55 mph normalizes to 1',
)
check(
  sampleIntensity(sample(0, 0, 0, { wind_mph: 0, rain_in_hr: 0.5, snow_in_hr: 0 }), 'rain') === 0.5,
  'rain 0.5 in/hr normalizes to 0.5',
)
check(
  sampleIntensity(sample(0, 0, 0, null), 'snow') === null,
  'missing weather is Unknown for weather metrics',
)

if (failures > 0) {
  console.error(`\n${failures} check(s) failed`)
  process.exit(1)
}
console.log('\nAll heatmap-aggregate checks passed')
