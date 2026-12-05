// F12 regression test: a plan result is bound to its submitted
// inputs; any later edit makes it stale. Pure predicate test —
// no browser involved.
// Run: npm run test:stale
import { isPlanStale, planInputsKey } from '../src/utils/stalePlan.ts'

let failures = 0
function check(condition, message) {
  if (condition) {
    console.log(`ok - ${message}`)
  } else {
    failures += 1
    console.error(`FAIL - ${message}`)
  }
}

const submitted = {
  origin: { lat: 32.7767, lon: -96.797 },
  destination: { lat: 29.7604, lon: -95.3698 },
  departure_at: '2026-12-06T08:00:00',
  departure_timezone: 'America/Chicago',
  load_lb: 20000,
  sampling_interval_miles: 25,
}

check(!isPlanStale(submitted, { ...submitted }), 'identical inputs are fresh')
check(
  !isPlanStale(submitted, { ...submitted, origin: { lat: 32.7767, lon: -96.797 } }),
  'equal coordinates in a new object are fresh',
)
check(
  isPlanStale(submitted, { ...submitted, load_lb: 40000 }),
  'load change makes the result stale (audit F12 scenario)',
)
check(
  isPlanStale(submitted, { ...submitted, destination: 'Austin, TX' }),
  'destination change makes the result stale',
)
check(
  isPlanStale(submitted, { ...submitted, departure_at: '2026-12-06T09:00:00' }),
  'departure change makes the result stale',
)
check(
  isPlanStale(submitted, { ...submitted, sampling_interval_miles: 10 }),
  'interval change makes the result stale',
)
check(
  isPlanStale(submitted, { ...submitted, departure_timezone: 'UTC' }),
  'timezone change makes the result stale',
)
check(
  !isPlanStale(
    { ...submitted, origin: 'Dallas, TX' },
    { ...submitted, origin: ' dallas, tx ' },
  ),
  'free-text places compare case/space-insensitively',
)
check(!isPlanStale(null, submitted), 'no snapshot yet is not stale')
check(!isPlanStale(submitted, null), 'no current inputs yet is not stale')
check(
  planInputsKey(submitted) === planInputsKey({ ...submitted }),
  'input key is deterministic',
)

if (failures > 0) {
  console.error(`\n${failures} check(s) failed`)
  process.exit(1)
}
console.log('\nAll stale-plan checks passed')
