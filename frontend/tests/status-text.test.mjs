// Waiting-text states: observable wording only — no hosting-cause
// speculation (no "waking up", no provider names).
// Run: node tests/status-text.test.mjs
import {
  LONG_WAIT_HINT_SECONDS,
  PLAN_TIMEOUT_MESSAGE,
  backendStatusText,
  planLoadingText,
} from '../src/utils/statusText.ts'

let failures = 0
function check(condition, message) {
  if (condition) {
    console.log(`ok - ${message}`)
  } else {
    failures += 1
    console.error(`FAIL - ${message}`)
  }
}

check(backendStatusText('checking') === 'Backend: connecting…', 'checking text')
check(
  backendStatusText('retrying') === 'Backend: connecting (retrying)…',
  'retrying text',
)
check(backendStatusText('ok') === 'Backend: connected', 'ok text')
check(backendStatusText('down') === 'Backend: unreachable', 'down text')

check(
  planLoadingText(0) === 'Calculating routes and weather…',
  'initial loading text',
)
check(
  planLoadingText(LONG_WAIT_HINT_SECONDS - 1) ===
    'Calculating routes and weather…',
  'no counter before the hint threshold',
)
check(
  planLoadingText(LONG_WAIT_HINT_SECONDS) ===
    `Still calculating (${LONG_WAIT_HINT_SECONDS}s)…`,
  'elapsed counter at the hint threshold',
)
check(planLoadingText(42) === 'Still calculating (42s)…', 'elapsed counter grows')

const all = [
  backendStatusText('checking'),
  backendStatusText('retrying'),
  backendStatusText('ok'),
  backendStatusText('down'),
  planLoadingText(0),
  planLoadingText(42),
  PLAN_TIMEOUT_MESSAGE,
].join(' ')
check(!/waking|render|free hosting/i.test(all), 'no hosting-cause speculation')
check(/timed out/.test(PLAN_TIMEOUT_MESSAGE), 'timeout message is actionable')

if (failures > 0) {
  console.error(`${failures} failure(s)`)
  process.exit(1)
}
console.log('all status-text checks passed')
