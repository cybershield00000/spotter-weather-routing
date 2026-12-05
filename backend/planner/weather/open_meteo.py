"""Open-Meteo weather client (tasks 036-040).

Open-Meteo (https://open-meteo.com) is free for non-commercial use
and needs no API key; this project uses it within those terms for a
technical assessment (see docs/DECISIONS.md D8). Requests are batched
across locations, deduplicated, and cached briefly to stay well
within fair-use limits.

Variables requested (task 037): wind_speed_10m, wind_gusts_10m, rain,
showers, snowfall, weather_code. Only wind_speed_10m (not gusts)
drives the official risk rules; gusts are display-only.

Unit conversion (task 038) is driven by the response ``hourly_units``
map, never assumed:
- wind km/h -> mph (divide by 1.609344); m/s and knots also handled.
- rain/showers mm -> inches (divide by 25.4).
- snowfall cm -> inches (divide by 2.54). Snowfall here is the
  hourly snowfall amount (new snow), not snow depth on the ground
  and not snow water equivalent.
Rain rate = rain + showers: in Open-Meteo, ``rain`` and ``showers``
are disjoint preceding-hour accumulations whose sum (plus snow water
equivalent) equals total ``precipitation``. Adding them therefore
does not double count; snowfall is tracked separately as the snow
rate and is never folded into the rain rate.

Matching to a checkpoint ETA (task 039) follows Open-Meteo semantics:
- wind_speed_10m / wind_gusts_10m / weather_code are instantaneous
  values at the stamped hour. Wind and gusts are linearly
  interpolated between adjacent hours; weather_code uses the nearest
  hour.
- rain / showers / snowfall are accumulations over the preceding
  hour: the value stamped T covers (T-1h, T]. An ETA of 14:30 is
  therefore matched to the accumulation stamped 15:00 (the first
  stamp at or after the ETA).

Missing data (task 040) is Unknown (None), never 0.
"""

import math
import os
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import requests

from planner.http_utils import DeadlineExceededError, request_with_retries

OPEN_METEO_URL = os.environ.get(
    'OPEN_METEO_URL', 'https://api.open-meteo.com/v1/forecast'
)
USER_AGENT = 'RouteShield/0.1 (Spotter assessment; contact: project owner)'
REQUEST_TIMEOUT = 20
HOURLY_VARIABLES = (
    'wind_speed_10m',
    'wind_gusts_10m',
    'rain',
    'showers',
    'snowfall',
    'weather_code',
)
MAX_LOCATIONS_PER_REQUEST = 100
COORD_DECIMALS = 4  # ~11 m; checkpoints this close share one forecast
CACHE_TTL_SECONDS = int(os.environ.get('OPEN_METEO_CACHE_TTL_SECONDS', '900'))

_KMH_PER_MPH = 1.609344
_MM_PER_INCH = 25.4
_CM_PER_INCH = 2.54


class WeatherError(Exception):
    """Weather provider failure (network, rate limit, bad response)."""

    def __init__(self, message, code='weather_error', retry_after_seconds=None):
        super().__init__(message)
        self.code = code
        self.retry_after_seconds = retry_after_seconds


@dataclass
class HourlySeries:
    """Imperial-unit hourly forecast for one location."""

    times: list = field(default_factory=list)  # aware UTC datetimes
    wind_mph: list = field(default_factory=list)
    wind_gusts_mph: list = field(default_factory=list)
    rain_in_hr: list = field(default_factory=list)
    snow_in_hr: list = field(default_factory=list)
    weather_code: list = field(default_factory=list)


def _safe_number(value):
    """Finite, non-negative real number, or None (R4).

    Provider payloads are untrusted input: booleans, numeric
    strings, NaN/infinity and negative values are all malformed for
    wind/rain/snow and become Unknown (None) — the same validity
    rule the risk engine applies — instead of being coerced by
    ``float()`` into plausible-looking data (wind=-1 previously
    counted as 100% coverage while risk said Unknown).
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number) or number < 0:
        return None
    return number


def _wind_to_mph(value, unit):
    number = _safe_number(value)
    if number is None:
        return None
    unit = (unit or '').lower()
    if unit in ('mph', 'mp/h'):
        return number
    if unit in ('km/h', 'kmh', 'kph'):
        return number / _KMH_PER_MPH
    if unit in ('m/s', 'ms'):
        return number * 2.2369362920544
    if unit in ('kn', 'knots'):
        return number * 1.1507794480235
    return None  # unknown unit: Unknown, never guessed


def _length_to_inches(value, unit):
    number = _safe_number(value)
    if number is None:
        return None
    unit = (unit or '').lower()
    if unit in ('inch', 'in', 'inches'):
        return number
    if unit == 'mm':
        return number / _MM_PER_INCH
    if unit == 'cm':
        return number / _CM_PER_INCH
    return None


def _safe_weather_code(value):
    """Optional display field: malformed codes are unavailable (R4).

    ``weather_code`` never drives risk classification, so a bad
    value must degrade to None instead of raising ValueError and
    turning an otherwise successful partial plan into HTTP 500.
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def parse_hourly(payload):
    """Convert one Open-Meteo location payload to an HourlySeries."""
    hourly = (payload or {}).get('hourly') or {}
    units = (payload or {}).get('hourly_units') or {}
    raw_times = hourly.get('time') or []
    series = HourlySeries()
    wind = hourly.get('wind_speed_10m') or []
    gusts = hourly.get('wind_gusts_10m') or []
    rain = hourly.get('rain') or []
    showers = hourly.get('showers') or []
    snowfall = hourly.get('snowfall') or []
    codes = hourly.get('weather_code') or []

    def at(values, index):
        return values[index] if index < len(values) else None

    for index, raw_time in enumerate(raw_times):
        try:
            moment = datetime.fromisoformat(str(raw_time))
        except ValueError:
            continue
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)  # we always request timezone=UTC
        rain_part = _length_to_inches(at(rain, index), units.get('rain'))
        shower_part = _length_to_inches(at(showers, index), units.get('showers'))
        # F01: rain and showers are independently required components of
        # the rain rate. If either is missing the sum is Unknown (None);
        # a missing component is never silently treated as 0, which
        # would fabricate a Low-risk forecast from absent data.
        if rain_part is None or shower_part is None:
            rain_rate = None
        else:
            rain_rate = rain_part + shower_part
        series.times.append(moment.astimezone(UTC))
        series.wind_mph.append(
            _wind_to_mph(at(wind, index), units.get('wind_speed_10m'))
        )
        series.wind_gusts_mph.append(
            _wind_to_mph(at(gusts, index), units.get('wind_gusts_10m'))
        )
        series.rain_in_hr.append(rain_rate)
        series.snow_in_hr.append(
            _length_to_inches(at(snowfall, index), units.get('snowfall'))
        )
        series.weather_code.append(_safe_weather_code(at(codes, index)))
    return series


def _interpolate(values, times, moment):
    """Linear interpolation of an instantaneous variable at ``moment``."""
    if not times or moment < times[0] or moment > times[-1]:
        return None
    for index in range(1, len(times)):
        if moment <= times[index]:
            before, after = values[index - 1], values[index]
            if before is None or after is None:
                return before if moment == times[index - 1] else (
                    after if moment == times[index] else None
                )
            span = (times[index] - times[index - 1]).total_seconds()
            if span <= 0:
                return after
            fraction = (moment - times[index - 1]).total_seconds() / span
            return before + (after - before) * fraction
    return values[-1]


def _accumulation_at(values, times, moment):
    """Preceding-hour accumulation covering ``moment`` (first stamp >= moment)."""
    for index, stamp in enumerate(times):
        if moment <= stamp:
            # The stamp exactly one hour before covers (stamp-1h, stamp];
            # a moment at the very first stamp's window start belongs to
            # the previous (unrequested) hour, so require moment > stamp-1h
            # unless it equals the stamp.
            if moment == stamp or moment > stamp - timedelta(hours=1):
                return values[index]
            return None
    return None


def _nearest_code(codes, times, moment):
    if not times or moment < times[0] - timedelta(minutes=30):
        return None
    if moment > times[-1] + timedelta(minutes=30):
        return None
    best_index, best_delta = None, None
    for index, stamp in enumerate(times):
        delta = abs((moment - stamp).total_seconds())
        # Ties resolve to the later hour, matching the accumulation
        # convention that an instant belongs to the hour ending after it.
        if best_delta is None or delta <= best_delta:
            best_index, best_delta = index, delta
    return codes[best_index] if best_index is not None else None


def weather_at(series, moment):
    """Forecast at ``moment`` (aware UTC), or None when Unknown.

    Returns a dict with wind_mph, wind_gusts_mph, rain_in_hr,
    snow_in_hr, weather_code. A dict is returned only when wind, rain
    and snow are all known; otherwise the checkpoint is Unknown so
    partial data is never presented as a complete forecast.
    """
    if series is None or not series.times:
        return None
    moment = moment.astimezone(UTC)
    wind = _interpolate(series.wind_mph, series.times, moment)
    rain = _accumulation_at(series.rain_in_hr, series.times, moment)
    snow = _accumulation_at(series.snow_in_hr, series.times, moment)
    if wind is None or rain is None or snow is None:
        return None
    # F02: return full float precision. Rounding here changed risk
    # classification at the official thresholds (e.g. rain 1.00004 ->
    # 1.0 turned No Travel into Severe). Values are rounded only when
    # formatted for display, never before a decision.
    return {
        'wind_mph': wind,
        'wind_gusts_mph': _interpolate(series.wind_gusts_mph, series.times, moment),
        'rain_in_hr': rain,
        'snow_in_hr': snow,
        'weather_code': _nearest_code(series.weather_code, series.times, moment),
    }


def _location_key(lat, lon):
    return (round(float(lat), COORD_DECIMALS), round(float(lon), COORD_DECIMALS))


class OpenMeteoClient:
    """Batched, deduplicated, short-TTL-cached Open-Meteo client."""

    def __init__(self, cache_ttl_seconds=CACHE_TTL_SECONDS):
        self.cache_ttl_seconds = cache_ttl_seconds
        self._cache = {}  # (lat, lon, start_date, end_date) -> (expiry, HourlySeries)

    def clear_cache(self):
        self._cache.clear()

    def fetch(self, locations, start, end, deadline=None):
        """Hourly series per unique location covering [start, end] (UTC).

        ``locations`` is an iterable of (lat, lon). Returns a dict
        keyed by rounded (lat, lon). Locations the provider does not
        answer for are simply absent (callers treat them as Unknown).
        Raises WeatherError when every batch fails; partial success
        is returned normally (see ``fetch_detailed``, F10).
        """
        results, failures = self.fetch_detailed(locations, start, end, deadline=deadline)
        if failures and not results:
            first = failures[0]
            raise WeatherError(
                first['message'], code=first['code'],
                retry_after_seconds=first.get('retry_after_seconds'),
            )
        return results

    def fetch_detailed(self, locations, start, end, deadline=None):
        """Like ``fetch`` but returns ``(results, failures)`` (F10).

        A failed batch no longer discards earlier successful
        batches: successes are returned, and each failure records
        the affected location keys plus the provider error so the
        caller can mark only those locations Unknown and warn
        accurately. Batches are bounded by ``deadline`` (F08); once
        it is exhausted remaining batches are recorded as failures
        without further upstream calls.
        """
        start_date = start.date().isoformat()
        end_date = end.date().isoformat()
        unique = {}
        for lat, lon in locations:
            unique[_location_key(lat, lon)] = (float(lat), float(lon))
        now = time.monotonic()
        results = {}
        missing = []
        for key, coords in unique.items():
            cached = self._cache.get((key[0], key[1], start_date, end_date))
            if cached and cached[0] > now:
                results[key] = cached[1]
            else:
                missing.append((key, coords))
        failures = []
        for offset in range(0, len(missing), MAX_LOCATIONS_PER_REQUEST):
            chunk = missing[offset:offset + MAX_LOCATIONS_PER_REQUEST]
            chunk_keys = [key for key, _coords in chunk]
            if deadline is not None and deadline.usable() <= 0:
                failures.append({
                    'locations': chunk_keys,
                    'code': 'provider_timeout',
                    'message': 'Weather request skipped: time budget exhausted.',
                    'retry_after_seconds': None,
                })
                continue
            try:
                payloads = self._request(
                    [coords for _, coords in chunk], start_date, end_date,
                    deadline=deadline,
                )
            except WeatherError as exc:
                failures.append({
                    'locations': chunk_keys,
                    'code': exc.code,
                    'message': str(exc),
                    'retry_after_seconds': exc.retry_after_seconds,
                })
                continue
            for (key, _coords), payload in zip(chunk, payloads, strict=False):
                # R4: isolate malformed payloads per location — one
                # bad location must not discard the batch's (or
                # earlier batches') successful series.
                try:
                    series = parse_hourly(payload)
                except Exception:
                    failures.append({
                        'locations': [key],
                        'code': 'invalid_provider_data',
                        'message': 'Weather provider returned malformed '
                                   'data for one location.',
                        'retry_after_seconds': None,
                    })
                    continue
                self._cache[(key[0], key[1], start_date, end_date)] = (
                    now + self.cache_ttl_seconds,
                    series,
                )
                results[key] = series
        return results, failures

    @staticmethod
    def _request(coords_list, start_date, end_date, deadline=None):
        params = {
            'latitude': ','.join(f'{lat:.4f}' for lat, _ in coords_list),
            'longitude': ','.join(f'{lon:.4f}' for _, lon in coords_list),
            'hourly': ','.join(HOURLY_VARIABLES),
            'timezone': 'UTC',
            'start_date': start_date,
            'end_date': end_date,
        }
        try:
            response = request_with_retries(
                'GET',
                OPEN_METEO_URL,
                params=params,
                headers={'User-Agent': USER_AGENT},
                timeout=REQUEST_TIMEOUT,
                deadline=deadline,
            )
        except DeadlineExceededError as exc:
            code = 'rate_limited' if exc.retry_after_seconds is not None else 'provider_timeout'
            raise WeatherError(
                str(exc), code=code, retry_after_seconds=exc.retry_after_seconds
            ) from exc
        except requests.Timeout as exc:
            raise WeatherError(
                'Weather provider timed out.', code='provider_timeout'
            ) from exc
        except requests.RequestException as exc:
            raise WeatherError(f'Weather provider unreachable: {exc}') from exc
        if response.status_code == 429:
            raise WeatherError('Weather provider rate limit reached.', code='rate_limited')
        if response.status_code >= 400:
            raise WeatherError(f'Weather provider returned HTTP {response.status_code}.')
        try:
            data = response.json()
        except ValueError as exc:
            raise WeatherError('Weather provider returned invalid JSON.') from exc
        if isinstance(data, dict) and data.get('error'):
            raise WeatherError(f"Weather provider error: {data.get('reason', 'unknown')}")
        # One location -> object; several -> list.
        return data if isinstance(data, list) else [data]


# Shared client so the cache survives across requests in one process.
default_client = OpenMeteoClient()


def series_for(series_by_key, lat, lon):
    """Look up the fetched series for a checkpoint coordinate."""
    return series_by_key.get(_location_key(lat, lon))
