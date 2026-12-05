// Child process for format-timezone.test.mjs (F03 regression).
// Runs under a caller-chosen TZ env var and prints how the trip-local
// formatters render fixed instants for trip timezone America/Chicago.
// Node's built-in type stripping imports the real format.ts directly.
import { formatLocalDateTime, formatLocalTime } from '../src/utils/format.ts'

const TRIP_TZ = 'America/Chicago'

const results = {
  // Audit example: 16:10 Chicago time must stay Dec 5, 4:10 PM on any device.
  audit: formatLocalDateTime('2026-12-05T16:10:00-06:00', TRIP_TZ),
  // Summer (CDT = UTC-5): 13:00Z is 8:00 AM in Chicago.
  summerDst: formatLocalDateTime('2026-07-06T13:00:00Z', TRIP_TZ),
  // Midnight crossing: 05:30Z is 11:30 PM the previous day in Chicago.
  midnight: formatLocalDateTime('2026-12-06T05:30:00Z', TRIP_TZ),
  timeOnly: formatLocalTime('2026-12-05T16:10:00-06:00', TRIP_TZ),
}

console.log(JSON.stringify(results))
