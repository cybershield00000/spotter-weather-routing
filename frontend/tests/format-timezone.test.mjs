// F03 regression test: trip-local times must render in the selected
// trip timezone (plan.departure_timezone), identical on any device.
//
// No test runner is installed in this frontend, so this is a plain
// Node script (Node >= 22 type stripping imports format.ts directly).
// Run: npm run test:format   (or: node tests/format-timezone.test.mjs)
//
// It spawns format-timezone-child.mjs under three device timezones
// (America/Chicago, UTC, Asia/Hebron) and requires byte-identical
// output, plus the expected Chicago wall-clock values.
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const childPath = fileURLToPath(new URL('./format-timezone-child.mjs', import.meta.url))
const DEVICE_TIMEZONES = ['America/Chicago', 'UTC', 'Asia/Hebron']

function runUnder(tz) {
  const out = execFileSync(process.execPath, [childPath], {
    env: { ...process.env, TZ: tz },
    encoding: 'utf8',
  })
  return JSON.parse(out.trim())
}

let failures = 0
function check(condition, message) {
  if (condition) {
    console.log(`ok - ${message}`)
  } else {
    failures += 1
    console.error(`FAIL - ${message}`)
  }
}

const outputs = DEVICE_TIMEZONES.map((tz) => ({ tz, result: runUnder(tz) }))
const [reference, ...rest] = outputs

for (const { tz, result } of rest) {
  check(
    JSON.stringify(result) === JSON.stringify(reference.result),
    `identical rendering under TZ=${tz} and TZ=${reference.tz}`,
  )
}

const r = reference.result
check(r.audit.includes('Dec 5') && r.audit.includes('4:10'),
  `audit instant renders as Dec 5, 4:10 PM Chicago time (got "${r.audit}")`)
check(r.summerDst.includes('Jul 6') && r.summerDst.includes('8:00'),
  `summer instant honors CDT offset (got "${r.summerDst}")`)
check(r.midnight.includes('Dec 5') && r.midnight.includes('11:30'),
  `midnight-crossing instant stays on Dec 5 in Chicago (got "${r.midnight}")`)
check(r.timeOnly.includes('4:10'),
  `time-only format honors trip timezone (got "${r.timeOnly}")`)

if (failures > 0) {
  console.error(`\n${failures} check(s) failed`)
  process.exit(1)
}
console.log('\nAll timezone checks passed')
