// F13 regression test: a delayed place-search response must not be
// accepted after blur/selection/submit invalidated it. Simulates the
// PlaceInput flow with delayed promises and the real guard predicate
// (no browser involved).
// Run: npm run test:search
import { shouldAcceptSearchResult } from '../src/utils/searchGuard.ts'

let failures = 0
function check(condition, message) {
  if (condition) {
    console.log(`ok - ${message}`)
  } else {
    failures += 1
    console.error(`FAIL - ${message}`)
  }
}

const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

// Minimal model of PlaceInput's request bookkeeping: a monotonically
// increasing request id (bumped on invalidate) plus a focused flag.
function makeField() {
  return { currentRequestId: 0, focused: true, accepted: [] }
}

async function search(field, ms) {
  const requestId = field.currentRequestId + 1
  field.currentRequestId = requestId
  await delay(ms) // network latency
  if (
    shouldAcceptSearchResult({
      requestId,
      currentRequestId: field.currentRequestId,
      focused: field.focused,
    })
  ) {
    field.accepted.push(requestId)
  }
}

function blurOutside(field) {
  // Mirrors PlaceInput onBlur-outside: invalidate + lose focus.
  field.currentRequestId += 1
  field.focused = false
}

function select(field) {
  // Mirrors PlaceInput handleSelect: invalidate in-flight search.
  field.currentRequestId += 1
}

// 1. Response arriving after blur must not reopen the list.
{
  const field = makeField()
  const pending = search(field, 20)
  blurOutside(field)
  await pending
  check(field.accepted.length === 0, 'result after blur is dropped')
}

// 2. Response arriving after a selection must be dropped.
{
  const field = makeField()
  const pending = search(field, 20)
  select(field)
  await pending
  check(field.accepted.length === 0, 'result after selection is dropped')
}

// 3. A newer search supersedes an older in-flight one.
{
  const field = makeField()
  const first = search(field, 30)
  const second = search(field, 5)
  await Promise.all([first, second])
  check(
    field.accepted.length === 1 && field.accepted[0] === 2,
    'only the latest search result is accepted',
  )
}

// 4. Normal case: still focused, still current -> accepted.
{
  const field = makeField()
  await search(field, 5)
  check(field.accepted.length === 1, 'current focused result is accepted')
}

// 5. Refocus alone does not resurrect an invalidated request.
{
  const field = makeField()
  const pending = search(field, 20)
  blurOutside(field)
  field.focused = true // user tabs back before the response lands
  await pending
  check(
    field.accepted.length === 0,
    'refocus does not resurrect an invalidated request',
  )
}

if (failures > 0) {
  console.error(`\n${failures} check(s) failed`)
  process.exit(1)
}
console.log('\nAll search-guard checks passed')
