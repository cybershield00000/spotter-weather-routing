"""Phase 5 tests: risk engine boundaries, load rules, miles, average.

Covers tasks 041-050 with the parametrized boundary sets from the
RouteShield plan (step 075 list). Pure-function tests: no HTTP, no DB.
"""

import pytest

from planner.risk.engine import (
    CheckpointRisk,
    RiskLevel,
    classify_rain,
    classify_snow,
    classify_wind,
    compute_average_risk,
    compute_risk_miles,
    evaluate_checkpoint,
    load_effect,
    segment_risk,
)

LOW = RiskLevel.LOW
MODERATE = RiskLevel.MODERATE
HIGH = RiskLevel.HIGH
SEVERE = RiskLevel.SEVERE
NO_TRAVEL = RiskLevel.NO_TRAVEL


def _weather(wind=10.0, rain=0.0, snow=0.0, gusts=None):
    return {
        'wind_mph': wind,
        'wind_gusts_mph': gusts,
        'rain_in_hr': rain,
        'snow_in_hr': snow,
        'weather_code': 0,
    }


# --- 041 enum ---

def test_risk_levels_enum_values():
    assert (LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL) == (0, 1, 2, 3, 4)
    assert LOW < MODERATE < HIGH < SEVERE < NO_TRAVEL
    assert [level.label for level in RiskLevel] == [
        'low', 'moderate', 'high', 'severe', 'no_travel',
    ]


def test_unknown_is_not_low():
    risk = evaluate_checkpoint(None, 20000)
    assert risk.level is None
    assert risk.label == 'unknown'
    assert risk.score is None
    assert risk.level != LOW


# --- 042 wind boundaries (no rounding before classification) ---

@pytest.mark.parametrize(
    'wind,expected',
    [
        (0.0, LOW),
        (24.99, LOW),
        (25, MODERATE),
        (34.99, MODERATE),
        (35, HIGH),
        (44.99, HIGH),
        (45, SEVERE),
        (54.99, SEVERE),
        (55, NO_TRAVEL),
        (80.0, NO_TRAVEL),
    ],
)
def test_wind_boundaries(wind, expected):
    assert classify_wind(wind) == expected


def test_wind_not_rounded_before_classification():
    # 24.999 would round to 25 at 0 decimals but must stay Low.
    assert classify_wind(24.999) == LOW
    assert classify_wind(54.999) == SEVERE


# --- 043 rain boundaries ---

@pytest.mark.parametrize(
    'rain,expected',
    [
        (0.0, LOW),
        (0.09, LOW),
        (0.10, MODERATE),
        (0.24, MODERATE),
        (0.25, HIGH),
        (0.49, HIGH),
        (0.50, SEVERE),
        (1.00, SEVERE),  # Severe top is inclusive (D1)
        (1.01, NO_TRAVEL),
    ],
)
def test_rain_boundaries(rain, expected):
    assert classify_rain(rain) == expected


# --- 044 snow boundaries ---

@pytest.mark.parametrize(
    'snow,expected',
    [
        (0.0, LOW),
        (0.49, LOW),
        (0.50, MODERATE),
        (0.99, MODERATE),
        (1.00, HIGH),
        (1.99, HIGH),
        (2.00, SEVERE),
        (3.00, SEVERE),  # Severe top is inclusive (D1)
        (3.01, NO_TRAVEL),
    ],
)
def test_snow_boundaries(snow, expected):
    assert classify_snow(snow) == expected


# --- 045 load rules (strict >) ---

@pytest.mark.parametrize(
    'wind,load,expected',
    [
        (55, 1000, NO_TRAVEL),      # >=55: No Travel for any load
        (60, 50000, NO_TRAVEL),
        (45, 30000, None),          # exactly 30,000 does NOT trigger
        (45, 30001, NO_TRAVEL),
        (54.99, 30001, NO_TRAVEL),
        (54.99, 30000, None),
        (35, 40000, None),          # exactly 40,000 does NOT trigger
        (35, 40001, SEVERE),
        (44.99, 40001, SEVERE),
        (44.99, 40000, None),
        (34.99, 50000, None),       # below 35 mph: no load elevation
        (25, 50000, None),
        (10, 50000, None),
    ],
)
def test_load_rules(wind, load, expected):
    assert load_effect(wind, load) == expected


def test_load_rule_elevates_checkpoint_risk():
    # Wind 40 mph alone is High; with load >40,000 the load rule makes Severe.
    assert evaluate_checkpoint(_weather(wind=40), 40000).level == HIGH
    assert evaluate_checkpoint(_weather(wind=40), 40001).level == SEVERE
    # Wind 48 mph alone is Severe; load >30,000 makes it No Travel.
    assert evaluate_checkpoint(_weather(wind=48), 30000).level == SEVERE
    assert evaluate_checkpoint(_weather(wind=48), 30001).level == NO_TRAVEL


# --- 046 combined risk ---

def test_combined_risk_is_max():
    # Severe snow + Low wind = Severe (task 046 success criterion).
    assert evaluate_checkpoint(_weather(wind=5, snow=2.5), 10000).level == SEVERE
    # High rain dominates Moderate wind.
    assert evaluate_checkpoint(_weather(wind=30, rain=0.30), 10000).level == HIGH
    # No Travel rain dominates everything.
    assert evaluate_checkpoint(_weather(wind=30, rain=1.5, snow=0.1), 10000).level == NO_TRAVEL
    # All low = Low.
    assert evaluate_checkpoint(_weather(wind=5, rain=0.01, snow=0.1), 10000).level == LOW


def test_gusts_never_drive_risk():
    risk = evaluate_checkpoint(_weather(wind=10, gusts=90), 50000)
    assert risk.level == LOW


# --- 047 reasons ---

def test_reasons_cite_values_and_fired_rules():
    risk = evaluate_checkpoint(_weather(wind=48, rain=0.0, snow=0.0), 35000)
    assert risk.level == NO_TRAVEL
    text = ' '.join(risk.reasons)
    assert '48' in text and '35,000' in text
    assert 'No Travel' in text
    assert risk.components == {
        'wind': 'severe', 'rain': 'low', 'snow': 'low', 'load': 'no_travel',
    }
    assert risk.to_dict()['score'] == 4


def test_reasons_for_plain_low_checkpoint():
    risk = evaluate_checkpoint(_weather(wind=10, rain=0.02, snow=0.0), 20000)
    assert risk.level == LOW
    assert any('Wind 10.00 mph is Low' in r for r in risk.reasons)
    assert risk.components['load'] is None


# --- missing / invalid values -> Unknown (D4) ---

@pytest.mark.parametrize(
    'weather',
    [
        None,
        {},
        {'wind_mph': None, 'rain_in_hr': 0.0, 'snow_in_hr': 0.0},
        {'wind_mph': 10.0, 'rain_in_hr': None, 'snow_in_hr': 0.0},
        {'wind_mph': 10.0, 'rain_in_hr': 0.0, 'snow_in_hr': None},
        {'wind_mph': float('nan'), 'rain_in_hr': 0.0, 'snow_in_hr': 0.0},
        {'wind_mph': -5.0, 'rain_in_hr': 0.0, 'snow_in_hr': 0.0},
        {'wind_mph': 'fast', 'rain_in_hr': 0.0, 'snow_in_hr': 0.0},
    ],
)
def test_missing_or_invalid_weather_is_unknown(weather):
    risk = evaluate_checkpoint(weather, 20000)
    assert risk.level is None
    assert risk.label == 'unknown'
    assert risk.reasons  # explains why


# --- 049 risk miles (higher endpoint per segment, D5) ---

def test_segment_risk_takes_higher_endpoint():
    assert segment_risk(LOW, SEVERE) == SEVERE
    assert segment_risk(HIGH, MODERATE) == HIGH
    assert segment_risk(LOW, None) is None
    assert segment_risk(None, None) is None


def test_risk_miles_sum_to_route_length():
    points = [(0.0, LOW), (25.0, LOW), (50.0, HIGH), (75.0, HIGH), (100.0, LOW), (110.0, LOW)]
    miles = compute_risk_miles(points)
    # Segments: 0-25 Low, 25-50 High (higher endpoint), 50-75 High,
    # 75-100 High (higher endpoint), 100-110 Low.
    assert miles['low'] == pytest.approx(35.0)
    assert miles['high'] == pytest.approx(75.0)
    assert sum(miles.values()) == pytest.approx(110.0)


def test_risk_miles_unknown_segments():
    points = [(0.0, LOW), (25.0, None), (50.0, LOW)]
    miles = compute_risk_miles(points)
    assert miles['unknown'] == pytest.approx(50.0)
    assert miles['low'] == pytest.approx(0.0)
    assert sum(miles.values()) == pytest.approx(50.0)


def test_risk_miles_no_travel_and_categories():
    points = [(0.0, NO_TRAVEL), (10.0, SEVERE), (20.0, MODERATE)]
    miles = compute_risk_miles(points)
    assert miles['no_travel'] == pytest.approx(10.0)  # higher endpoint of seg 1
    assert miles['severe'] == pytest.approx(10.0)
    assert set(miles) == {'low', 'moderate', 'high', 'severe', 'no_travel', 'unknown'}


# --- 050 distance-weighted average risk ---

def test_average_risk_distance_weighted():
    # 75 high miles (score 2) + 35 low miles (score 0) over 110 mi.
    miles = {'low': 35.0, 'moderate': 0.0, 'high': 75.0, 'severe': 0.0,
             'no_travel': 0.0, 'unknown': 0.0}
    result = compute_average_risk(miles)
    assert result.average == pytest.approx(150.0 / 110.0, abs=1e-4)
    assert result.coverage_ratio == 1.0
    assert result.known_miles == pytest.approx(110.0)


def test_average_risk_unequal_segments_not_checkpoint_count():
    # One long Low segment + one short Severe segment: distance weighting
    # must dominate (a per-checkpoint average would give 1.5).
    points = [(0.0, LOW), (100.0, LOW), (110.0, SEVERE)]
    miles = compute_risk_miles(points)
    result = compute_average_risk(miles)
    assert result.average == pytest.approx((10 * 3) / 110.0, abs=1e-4)


def test_average_risk_unknown_handled_separately():
    miles = {'low': 50.0, 'moderate': 0.0, 'high': 0.0, 'severe': 50.0,
             'no_travel': 0.0, 'unknown': 100.0}
    result = compute_average_risk(miles)
    # Average over known miles only: (50*0 + 50*3) / 100 = 1.5, coverage 0.5.
    assert result.average == pytest.approx(1.5)
    assert result.coverage_ratio == pytest.approx(0.5)
    assert result.known_miles == pytest.approx(100.0)
    assert result.total_miles == pytest.approx(200.0)


def test_average_risk_all_unknown_is_none():
    miles = {'low': 0.0, 'moderate': 0.0, 'high': 0.0, 'severe': 0.0,
             'no_travel': 0.0, 'unknown': 110.0}
    result = compute_average_risk(miles)
    assert result.average is None
    assert result.coverage_ratio == 0.0


def test_checkpoint_risk_dict_shape():
    risk = CheckpointRisk(level=HIGH, reasons=['x'], components={})
    assert risk.to_dict() == {'level': 'high', 'score': 2, 'reasons': ['x']}
    unknown = CheckpointRisk(level=None, reasons=['y'], components={})
    assert unknown.to_dict() == {'level': 'unknown', 'score': None, 'reasons': ['y']}
