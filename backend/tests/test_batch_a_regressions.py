"""Batch A regression tests (audit findings F01, F02, F11).

These tests encode the counterexamples from the 2026-12-05 technical
audit (RouteShield_Technical_Audit_AR.md) against audited commit
a330a5e. Each test fails on the pre-fix code and passes after the
Batch A repair:

- F01: a missing rain or showers component must stay Unknown, never 0.
- F02: full float precision must flow through classification, risk
  miles, eligibility and ranking; rounding is display-only.
- F11: every forecast frame carries its own known/total/coverage so a
  missing slider hour can never look like Low risk.

F03 (timezone display) is frontend-only and is covered by
frontend/tests/format-timezone.test.mjs.
"""

from datetime import UTC, datetime, timedelta

import pytest

from planner.risk.engine import CheckpointRisk, RiskLevel, evaluate_checkpoint
from planner.risk.recommendation import recommend, summarize_route
from planner.routing.models import Route
from planner.weather.checkpoints import sample_checkpoints
from planner.weather.open_meteo import HourlySeries, WeatherError, parse_hourly, weather_at
from planner.weather.service import attach_weather

DEPARTURE = datetime(2026, 12, 6, 8, 0, tzinfo=UTC)
LOAD_LB = 20000


def _imperial_payload(hours=3, start=datetime(2026, 12, 6, 0, 0), wind=10.0,
                      rain=0.0, showers=0.0, snow=0.0, code=0):
    """Open-Meteo-style payload already in imperial units (exact values)."""
    times = [
        (start + timedelta(hours=h)).strftime('%Y-%m-%dT%H:%M') for h in range(hours)
    ]

    def col(value):
        return list(value) if isinstance(value, (list, tuple)) else [value] * hours

    return {
        'hourly_units': {
            'wind_speed_10m': 'mph',
            'wind_gusts_10m': 'mph',
            'rain': 'inch',
            'showers': 'inch',
            'snowfall': 'inch',
            'weather_code': 'wmo code',
        },
        'hourly': {
            'time': times,
            'wind_speed_10m': col(wind),
            'wind_gusts_10m': col(15.0),
            'rain': col(rain),
            'showers': col(showers),
            'snowfall': col(snow),
            'weather_code': col(code),
        },
    }


def _series(wind, rain, snow, start=datetime(2026, 12, 6, 0, 0, tzinfo=UTC)):
    """HourlySeries with per-hour lists (imperial units, full precision)."""
    series = HourlySeries()
    count = len(wind)
    for h in range(count):
        series.times.append(start + timedelta(hours=h))
        series.wind_mph.append(wind[h])
        series.wind_gusts_mph.append(None)
        series.rain_in_hr.append(rain[h])
        series.snow_in_hr.append(snow[h])
        series.weather_code.append(0)
    return series


def _risk(level):
    return CheckpointRisk(level=level)


# --- F01: missing precipitation component stays Unknown -------------------

def test_f01_rain_missing_showers_zero_is_unknown():
    series = parse_hourly(_imperial_payload(rain=[None, None, None], showers=0.0))
    assert series.rain_in_hr[0] is None  # never 0.0


def test_f01_showers_missing_rain_zero_is_unknown():
    series = parse_hourly(_imperial_payload(rain=0.0, showers=[None, None, None]))
    assert series.rain_in_hr[0] is None  # never 0.0


def test_f01_both_components_missing_is_unknown():
    series = parse_hourly(
        _imperial_payload(rain=[None, None, None], showers=[None, None, None])
    )
    assert series.rain_in_hr[0] is None


def test_f01_both_components_present_true_zero_is_zero():
    series = parse_hourly(_imperial_payload(rain=0.0, showers=0.0))
    assert series.rain_in_hr[0] == 0.0


def test_f01_components_still_sum_when_both_present():
    series = parse_hourly(_imperial_payload(rain=0.2, showers=0.05))
    assert series.rain_in_hr[0] == pytest.approx(0.25)


def test_f01_missing_component_full_pipeline_not_recommended():
    # parse -> weather_at -> risk -> eligibility -> recommendation.
    series = parse_hourly(_imperial_payload(rain=[None, None, None], showers=0.0))
    weather = weather_at(series, series.times[1])
    assert weather is None  # Unknown, never a complete Low forecast
    risk = evaluate_checkpoint(weather, LOAD_LB)
    assert risk.level is None

    incomplete = summarize_route(
        'route-a', 100.0, 3600.0, [(0.0, risk), (100.0, risk)]
    )
    assert incomplete.eligible is False

    low = _risk(RiskLevel.LOW)
    complete = summarize_route('route-b', 100.0, 7200.0, [(0.0, low), (100.0, low)])
    recommended, _reason = recommend([incomplete, complete])
    assert recommended == 'route-b'  # the incomplete route is never picked
    recommended_alone, _reason = recommend([incomplete])
    assert recommended_alone is None


def test_f01_true_zero_full_pipeline_is_low_and_recommended():
    series = parse_hourly(_imperial_payload(rain=0.0, showers=0.0))
    weather = weather_at(series, series.times[1])
    assert weather is not None
    assert weather['rain_in_hr'] == 0.0
    risk = evaluate_checkpoint(weather, LOAD_LB)
    assert risk.level == RiskLevel.LOW
    summary = summarize_route('route-a', 100.0, 3600.0, [(0.0, risk), (100.0, risk)])
    assert summary.eligible is True
    recommended, _reason = recommend([summary])
    assert recommended == 'route-a'


# --- F02: precision through classification and ranking ---------------------

def test_f02_rain_just_above_severe_max_is_no_travel():
    # Raw rain 1.00004 in/hr is > 1.00 -> No Travel. Rounding to 4dp
    # before classification turned it into 1.0 -> Severe (eligible).
    series = _series([10.0] * 3, [1.00004] * 3, [0.0] * 3)
    weather = weather_at(series, series.times[1])
    assert weather['rain_in_hr'] == pytest.approx(1.00004)
    assert weather['rain_in_hr'] > 1.0
    assert evaluate_checkpoint(weather, LOAD_LB).level == RiskLevel.NO_TRAVEL


def test_f02_snow_just_above_severe_max_is_no_travel():
    series = _series([10.0] * 3, [0.0] * 3, [3.00004] * 3)
    weather = weather_at(series, series.times[1])
    assert weather['snow_in_hr'] == pytest.approx(3.00004)
    assert weather['snow_in_hr'] > 3.0
    assert evaluate_checkpoint(weather, LOAD_LB).level == RiskLevel.NO_TRAVEL


def test_f02_interpolated_wind_below_55_is_severe_not_no_travel():
    # Wind interpolates to 54.996 mph at the ETA: Severe band (45-<55).
    # Rounding to 2dp before classification made it 55.0 -> No Travel.
    series = _series([54.992, 55.0, 55.0], [0.0] * 3, [0.0] * 3)
    moment = series.times[0] + timedelta(minutes=30)
    weather = weather_at(series, moment)
    assert weather['wind_mph'] == pytest.approx(54.996, abs=1e-9)
    assert weather['wind_mph'] < 55.0
    assert evaluate_checkpoint(weather, LOAD_LB).level == RiskLevel.SEVERE


def test_f02_average_below_display_precision_decides_ranking():
    # Route A average 0.2; route B average 0.200002 but faster. The
    # lexicographic order puts average risk before travel time, so A
    # must win. Pre-fix, miles rounded to 2dp (and average to 4dp)
    # made them tie and the faster, worse route won.
    low, moderate = _risk(RiskLevel.LOW), _risk(RiskLevel.MODERATE)
    route_a = summarize_route(
        'route-a', 100.0, 7200.0, [(0.0, low), (80.0, low), (100.0, moderate)]
    )
    route_b = summarize_route(
        'route-b', 100.0, 3600.0, [(0.0, low), (79.9998, low), (100.0, moderate)]
    )
    assert route_a.average_risk == pytest.approx(0.2, abs=1e-12)
    assert route_b.average_risk == pytest.approx(0.200002, abs=1e-9)
    assert route_b.average_risk > route_a.average_risk
    recommended, _reason = recommend([route_a, route_b])
    assert recommended == 'route-a'


def test_f02_severe_miles_below_display_precision_decide_ranking():
    # Route B has 0.004 severe miles (below 2dp display precision) and
    # is faster. Fewest severe miles is the first ranking term, so the
    # clean route A must win. Pre-fix, severe miles rounded to 0.0 and
    # the average (1.2e-6) rounded to 0.0, so B won on travel time.
    low, severe = _risk(RiskLevel.LOW), _risk(RiskLevel.SEVERE)
    route_a = summarize_route(
        'route-a', 10000.0, 7200.0, [(0.0, low), (10000.0, low)]
    )
    route_b = summarize_route(
        'route-b', 10000.0, 3600.0, [(0.0, severe), (0.004, low), (10000.0, low)]
    )
    assert route_b.severe_miles == pytest.approx(0.004, abs=1e-12)
    assert route_b.severe_miles > 0.0
    recommended, _reason = recommend([route_a, route_b])
    assert recommended == 'route-a'


def test_f02_high_miles_below_display_precision_decide_ranking():
    # Same guard for the second ranking term (fewest High miles).
    low, high = _risk(RiskLevel.LOW), _risk(RiskLevel.HIGH)
    route_a = summarize_route(
        'route-a', 10000.0, 7200.0, [(0.0, low), (10000.0, low)]
    )
    route_b = summarize_route(
        'route-b', 10000.0, 3600.0, [(0.0, high), (0.004, low), (10000.0, low)]
    )
    assert route_b.high_miles == pytest.approx(0.004, abs=1e-12)
    assert route_b.high_miles > 0.0
    recommended, _reason = recommend([route_a, route_b])
    assert recommended == 'route-a'


# --- F11: per-frame forecast coverage --------------------------------------

def _straight_route(total_miles=110.0, duration=7200.0):
    lon_span = total_miles / 69.0934
    return Route(
        id='route-1',
        geometry=[(0.0, 0.0), (0.0, lon_span / 2), (0.0, lon_span)],
        distance_miles=total_miles,
        duration_seconds=duration,
        provider='test',
    )


def _covering_series(start, hours):
    return _series([10.0] * hours, [0.0] * hours, [0.0] * hours, start=start)


class _FakeClient:
    """Weather client stub returning canned series per rounded location."""

    def __init__(self, series_by_key=None, error=None):
        self.series_by_key = series_by_key or {}
        self.error = error

    def fetch(self, locations, start, end):
        if self.error is not None:
            raise self.error
        return dict(self.series_by_key)


def _key(lat, lon):
    return (round(float(lat), 4), round(float(lon), 4))


def test_f11_frame_coverage_all_known():
    route = _straight_route()
    checkpoints = sample_checkpoints(route, 25, DEPARTURE)
    series = _covering_series(DEPARTURE - timedelta(hours=2), 60)
    client = _FakeClient({_key(cp.lat, cp.lon): series for cp in checkpoints})
    frames, _ref, coverage, _warnings = attach_weather(
        [(route, checkpoints)], DEPARTURE, UTC, client=client
    )
    assert coverage['known'] == coverage['total'] == len(checkpoints)
    assert len(frames) == 49
    for frame in frames:
        assert frame['coverage'] == {
            'known': len(checkpoints),
            'total': len(checkpoints),
            'ratio': 1.0,
        }


def test_f11_frame_coverage_all_unknown():
    route = _straight_route()
    checkpoints = sample_checkpoints(route, 25, DEPARTURE)
    client = _FakeClient(error=WeatherError('boom'))
    frames, _ref, coverage, _warnings = attach_weather(
        [(route, checkpoints)], DEPARTURE, UTC, client=client
    )
    assert coverage['known'] == 0
    for frame in frames:
        assert frame['coverage']['known'] == 0
        assert frame['coverage']['total'] == len(checkpoints)
        assert frame['coverage']['ratio'] == 0.0


def test_f11_frame_coverage_mixed():
    route = _straight_route()
    checkpoints = sample_checkpoints(route, 25, DEPARTURE)
    series = _covering_series(DEPARTURE - timedelta(hours=2), 60)
    # Only the first half of the locations get a forecast.
    known_cps = checkpoints[:3]
    client = _FakeClient({_key(cp.lat, cp.lon): series for cp in known_cps})
    frames, _ref, coverage, _warnings = attach_weather(
        [(route, checkpoints)], DEPARTURE, UTC, client=client
    )
    assert coverage['known'] == 3
    assert coverage['total'] == len(checkpoints)
    assert frames[0]['coverage']['known'] == 3
    assert frames[0]['coverage']['total'] == len(checkpoints)
    assert frames[0]['coverage']['ratio'] == pytest.approx(3 / len(checkpoints))


def test_f11_eta_complete_but_plus48_frame_missing():
    # Forecast covers every checkpoint ETA (2 h trip) but ends long
    # before the +48 h slider frame. ETA coverage stays 100% and the
    # recommendation is unaffected; only the +48 frame is empty.
    route = _straight_route(duration=7200.0)
    checkpoints = sample_checkpoints(route, 25, DEPARTURE)
    series = _covering_series(DEPARTURE - timedelta(hours=2), 14)  # ..+11h
    client = _FakeClient({_key(cp.lat, cp.lon): series for cp in checkpoints})
    frames, _ref, coverage, _warnings = attach_weather(
        [(route, checkpoints)], DEPARTURE, UTC, client=client
    )
    assert coverage['known'] == coverage['total'] == len(checkpoints)
    assert frames[0]['coverage']['known'] == len(checkpoints)
    assert frames[48]['coverage']['known'] == 0
    assert frames[48]['coverage']['total'] == len(checkpoints)
    assert frames[48]['coverage']['ratio'] == 0.0
    # F09: frames carry compact values (None = Unknown), aligned
    # with forecast_locations() order.
    assert all(value is None for value in frames[48]['values'])

    # Recommendation uses ETA-matched weather only: still eligible.
    risks = [(cp.distance_miles, evaluate_checkpoint(cp.weather, LOAD_LB))
             for cp in checkpoints]
    summary = summarize_route(route.id, route.distance_miles,
                              route.duration_seconds, risks)
    assert summary.eligible is True
    recommended, _reason = recommend([summary])
    assert recommended == 'route-1'
