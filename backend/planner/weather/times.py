"""Timezone handling (task 035).

Policy (docs/DECISIONS.md D9): all internal computation and weather
matching use UTC absolute time. The user's chosen departure timezone
is kept only for interpreting a naive departure string and for
display. Because matching is done on the UTC instant, the display
timezone can never shift which forecast hour is matched.

Accepted request shape:
- ``departure_at``: ISO 8601, with offset (e.g. ``2026-12-06T08:00:00-06:00``
  or ``...Z``) or naive (``2026-12-06T08:00:00``).
- ``departure_timezone``: optional IANA name (e.g. ``America/Chicago``).
  A naive ``departure_at`` is interpreted in this timezone; without
  one it is interpreted as UTC (documented, never the server's local
  zone and never assumed to be the origin city's zone).
"""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class TimezoneError(ValueError):
    """Raised for an unknown IANA timezone name."""


def resolve_timezone(name):
    """Return a ZoneInfo for an IANA name, or UTC when name is empty."""
    if name is None or (isinstance(name, str) and not name.strip()):
        return UTC
    try:
        return ZoneInfo(str(name).strip())
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise TimezoneError(f'Unknown timezone: {name!r}') from exc


def parse_departure_with_timezone(value, timezone_name=None):
    """Parse a departure into (utc_datetime, display_tzinfo, tz_name).

    - Aware input keeps its instant; display zone is the requested
      ``timezone_name`` when given, else the input's own offset zone
      rendered as UTC-equivalent display in UTC.
    - Naive input is interpreted in ``timezone_name`` (or UTC).
    Returns the instant converted to UTC plus the zone to display in.
    """
    display_tz = resolve_timezone(timezone_name)
    tz_name = str(timezone_name).strip() if timezone_name else 'UTC'
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value).strip()
        if text.endswith('Z'):
            text = text[:-1] + '+00:00'
        parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=display_tz)
    elif not timezone_name:
        # Aware input without an explicit display zone: display in UTC
        # so the echoed times are unambiguous.
        display_tz = UTC
        tz_name = 'UTC'
    return parsed.astimezone(UTC), display_tz, tz_name


def format_in_timezone(moment_utc, tzinfo):
    """ISO 8601 string for a UTC instant shown in ``tzinfo``."""
    if moment_utc is None:
        return None
    return moment_utc.astimezone(tzinfo).isoformat()
