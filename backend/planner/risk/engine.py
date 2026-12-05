"""Pure risk engine (Phase 5, tasks 041-050).

All official Spotter thresholds live in this module and nowhere else
(task 048): wind/rain/snow bands per docs/DECISIONS.md D1, load rules
per D2, segment miles per D5, missing data per D4. Every function here
is pure — no network, no Django, no database — so the engine can be
tested independently and fast.

Units (D6): wind mph, rain in/hr, snow in/hr, load lb, distance miles.
Values are never rounded before classification (task 042).
"""

import math
from dataclasses import dataclass, field
from enum import IntEnum


class RiskLevel(IntEnum):
    """Risk levels (task 041). Unknown is deliberately NOT a member:
    it is represented by ``None`` so it can never compare equal to Low.
    """

    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self):
        return {
            RiskLevel.LOW: 'low',
            RiskLevel.MODERATE: 'moderate',
            RiskLevel.HIGH: 'high',
            RiskLevel.SEVERE: 'severe',
            RiskLevel.NO_TRAVEL: 'no_travel',
        }[self]

    @property
    def display(self):
        return {
            RiskLevel.LOW: 'Low',
            RiskLevel.MODERATE: 'Moderate',
            RiskLevel.HIGH: 'High',
            RiskLevel.SEVERE: 'Severe',
            RiskLevel.NO_TRAVEL: 'No Travel',
        }[self]


UNKNOWN_LABEL = 'unknown'

# --- Central thresholds (the ONLY place these numbers appear) ---------
# Wind bands (D1): <25 Low; 25-<35 Moderate; 35-<45 High; 45-<55 Severe;
# >=55 No Travel.
WIND_MODERATE_MIN_MPH = 25.0
WIND_HIGH_MIN_MPH = 35.0
WIND_SEVERE_MIN_MPH = 45.0
WIND_NO_TRAVEL_MIN_MPH = 55.0

# Rain bands (D1): <0.10 Low; 0.10-<0.25 Moderate; 0.25-<0.50 High;
# 0.50-<=1.00 Severe; >1.00 No Travel. Note the Severe top is inclusive.
RAIN_MODERATE_MIN_IN_HR = 0.10
RAIN_HIGH_MIN_IN_HR = 0.25
RAIN_SEVERE_MIN_IN_HR = 0.50
RAIN_SEVERE_MAX_IN_HR = 1.00  # inclusive; strictly above is No Travel

# Snow bands (D1): <0.5 Low; 0.5-<1.0 Moderate; 1.0-<2.0 High;
# 2.0-<=3.0 Severe; >3.0 No Travel. Severe top inclusive.
SNOW_MODERATE_MIN_IN_HR = 0.5
SNOW_HIGH_MIN_IN_HR = 1.0
SNOW_SEVERE_MIN_IN_HR = 2.0
SNOW_SEVERE_MAX_IN_HR = 3.0  # inclusive; strictly above is No Travel

# Load rules (D2, strict ">"): wind 45-<55 + load >30,000 -> No Travel;
# wind 35-<45 + load >40,000 -> Severe. Exactly 30,000/40,000 do not trigger.
LOAD_NO_TRAVEL_THRESHOLD_LB = 30000.0
LOAD_SEVERE_THRESHOLD_LB = 40000.0

RISK_MILES_KEYS = ('low', 'moderate', 'high', 'severe', 'no_travel', 'unknown')


def _valid_number(value):
    """True for a finite, non-negative real number (bools excluded)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(value) and value >= 0


def classify_wind(wind_mph):
    """Wind band (task 042). None/invalid -> None (Unknown)."""
    if not _valid_number(wind_mph):
        return None
    if wind_mph >= WIND_NO_TRAVEL_MIN_MPH:
        return RiskLevel.NO_TRAVEL
    if wind_mph >= WIND_SEVERE_MIN_MPH:
        return RiskLevel.SEVERE
    if wind_mph >= WIND_HIGH_MIN_MPH:
        return RiskLevel.HIGH
    if wind_mph >= WIND_MODERATE_MIN_MPH:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def classify_rain(rain_in_hr):
    """Rain band (task 043). None/invalid -> None (Unknown)."""
    if not _valid_number(rain_in_hr):
        return None
    if rain_in_hr > RAIN_SEVERE_MAX_IN_HR:
        return RiskLevel.NO_TRAVEL
    if rain_in_hr >= RAIN_SEVERE_MIN_IN_HR:
        return RiskLevel.SEVERE
    if rain_in_hr >= RAIN_HIGH_MIN_IN_HR:
        return RiskLevel.HIGH
    if rain_in_hr >= RAIN_MODERATE_MIN_IN_HR:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def classify_snow(snow_in_hr):
    """Snow band (task 044). None/invalid -> None (Unknown)."""
    if not _valid_number(snow_in_hr):
        return None
    if snow_in_hr > SNOW_SEVERE_MAX_IN_HR:
        return RiskLevel.NO_TRAVEL
    if snow_in_hr >= SNOW_SEVERE_MIN_IN_HR:
        return RiskLevel.SEVERE
    if snow_in_hr >= SNOW_HIGH_MIN_IN_HR:
        return RiskLevel.HIGH
    if snow_in_hr >= SNOW_MODERATE_MIN_IN_HR:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def load_effect(wind_mph, load_lb):
    """Load-rule elevation (task 045), applied literally with strict ">".

    Returns the RiskLevel the load rules impose, or None when no load
    rule fires (the wind band alone then decides). Wind >= 55 mph is
    No Travel for any load; that is also the wind band, and is returned
    here so the reason can cite the load rule explicitly.
    """
    if not _valid_number(wind_mph) or not _valid_number(load_lb):
        return None
    if wind_mph >= WIND_NO_TRAVEL_MIN_MPH:
        return RiskLevel.NO_TRAVEL
    if wind_mph >= WIND_SEVERE_MIN_MPH and load_lb > LOAD_NO_TRAVEL_THRESHOLD_LB:
        return RiskLevel.NO_TRAVEL
    if (
        WIND_HIGH_MIN_MPH <= wind_mph < WIND_SEVERE_MIN_MPH
        and load_lb > LOAD_SEVERE_THRESHOLD_LB
    ):
        return RiskLevel.SEVERE
    return None


@dataclass(frozen=True)
class CheckpointRisk:
    """Result of evaluating one checkpoint (tasks 046-047).

    ``level`` is None for Unknown (missing/invalid weather, D4).
    ``reasons`` are human-readable strings generated from the rules
    that actually fired, including the values that caused them.
    ``components`` keeps the per-factor levels for display/debugging.
    """

    level: RiskLevel | None
    reasons: list = field(default_factory=list)
    components: dict = field(default_factory=dict)

    @property
    def is_unknown(self):
        return self.level is None

    @property
    def score(self):
        return int(self.level) if self.level is not None else None

    @property
    def label(self):
        return self.level.label if self.level is not None else UNKNOWN_LABEL

    def to_dict(self):
        return {'level': self.label, 'score': self.score, 'reasons': list(self.reasons)}


def _fmt(value, decimals=2):
    return f'{float(value):,.{decimals}f}'


def evaluate_checkpoint(weather, load_lb):
    """Combined checkpoint risk = max(wind, rain, snow, load) (task 046).

    ``weather`` is the ETA-matched dict from the weather service
    ({wind_mph, wind_gusts_mph, rain_in_hr, snow_in_hr, weather_code})
    or None. If wind, rain, or snow is missing/invalid the checkpoint
    is Unknown (D4) — never Low. Gusts never drive classification.
    """
    if not isinstance(weather, dict):
        return CheckpointRisk(
            level=None,
            reasons=[
                'Weather forecast unavailable for this checkpoint; '
                'risk is Unknown (never treated as Low).'
            ],
            components={'wind': None, 'rain': None, 'snow': None, 'load': None},
        )

    wind = weather.get('wind_mph')
    rain = weather.get('rain_in_hr')
    snow = weather.get('snow_in_hr')
    wind_level = classify_wind(wind)
    rain_level = classify_rain(rain)
    snow_level = classify_snow(snow)
    components = {
        'wind': wind_level.label if wind_level is not None else None,
        'rain': rain_level.label if rain_level is not None else None,
        'snow': snow_level.label if snow_level is not None else None,
        'load': None,
    }

    missing = []
    if wind_level is None:
        missing.append('wind')
    if rain_level is None:
        missing.append('rain')
    if snow_level is None:
        missing.append('snow')
    if missing:
        return CheckpointRisk(
            level=None,
            reasons=[
                f"Missing {', '.join(missing)} forecast for this checkpoint; "
                'risk is Unknown (never treated as Low).'
            ],
            components=components,
        )

    load_level = load_effect(wind, load_lb)
    components['load'] = load_level.label if load_level is not None else None

    candidates = [wind_level, rain_level, snow_level]
    if load_level is not None:
        candidates.append(load_level)
    level = max(candidates)

    reasons = [
        f'Wind {_fmt(wind)} mph is {wind_level.display}.',
        f'Rain {_fmt(rain)} in/hr is {rain_level.display}.',
        f'Snow {_fmt(snow)} in/hr is {snow_level.display}.',
    ]
    if load_level is not None:
        if wind >= WIND_NO_TRAVEL_MIN_MPH:
            reasons.append(
                f'Wind {_fmt(wind)} mph is at or above '
                f'{_fmt(WIND_NO_TRAVEL_MIN_MPH, 0)} mph: No Travel for any load.'
            )
        elif load_level == RiskLevel.NO_TRAVEL:
            reasons.append(
                f'Wind {_fmt(wind)} mph with load {_fmt(load_lb, 0)} lb '
                f'(> {_fmt(LOAD_NO_TRAVEL_THRESHOLD_LB, 0)} lb) is No Travel '
                'under the load rules.'
            )
        else:
            reasons.append(
                f'Wind {_fmt(wind)} mph with load {_fmt(load_lb, 0)} lb '
                f'(> {_fmt(LOAD_SEVERE_THRESHOLD_LB, 0)} lb) is Severe '
                'under the load rules.'
            )
    reasons.append(f'Overall risk is {level.display} (highest of wind, rain, snow, load).')
    return CheckpointRisk(level=level, reasons=reasons, components=components)


def segment_risk(level_a, level_b):
    """Risk of the segment between two checkpoints (task 049, D5):
    the higher of its two endpoints. If either endpoint is Unknown
    (None), the segment is Unknown — missing data is never averaged away.
    """
    if level_a is None or level_b is None:
        return None
    return max(level_a, level_b)


def compute_risk_miles(distances_and_levels):
    """Miles per risk category (task 049).

    ``distances_and_levels`` is an ordered iterable of
    (distance_miles, RiskLevel | None) for consecutive checkpoints.
    Each segment between consecutive checkpoints takes the higher
    endpoint risk (D5). Category miles sum to the route length
    (last distance - first distance) within float rounding. These are
    sample-based estimates, not continuous measurements.
    """
    miles = {key: 0.0 for key in RISK_MILES_KEYS}
    points = list(distances_and_levels)
    for (dist_a, level_a), (dist_b, level_b) in zip(points, points[1:], strict=False):
        length = float(dist_b) - float(dist_a)
        if length <= 0:
            continue
        seg_level = segment_risk(level_a, level_b)
        key = seg_level.label if seg_level is not None else UNKNOWN_LABEL
        miles[key] += length
    # F02: full precision — these miles feed eligibility and the
    # lexicographic ranking; rounding to display precision first made
    # distinct routes tie and let a faster, worse route win.
    return miles


@dataclass(frozen=True)
class AverageRisk:
    """Distance-weighted average risk (task 050).

    ``average`` is computed over KNOWN miles only:
    sum(segment_miles x score) / known_miles. When some miles are
    Unknown, ``average`` describes only the known portion and
    ``coverage_ratio`` (< 1.0) says how much of the route it covers —
    a partial average is never presented as a full-route average
    (see docs/DECISIONS.md D11). ``average`` is None when no miles
    are known.
    """

    average: float | None
    known_miles: float
    total_miles: float
    coverage_ratio: float | None


def compute_average_risk(risk_miles):
    """Distance-weighted average from a risk-miles dict (task 050)."""
    total = sum(float(risk_miles.get(key, 0.0)) for key in RISK_MILES_KEYS)
    unknown = float(risk_miles.get(UNKNOWN_LABEL, 0.0))
    known = total - unknown
    if total <= 0:
        return AverageRisk(average=None, known_miles=0.0, total_miles=0.0, coverage_ratio=None)
    if known <= 0:
        return AverageRisk(
            average=None, known_miles=0.0, total_miles=total, coverage_ratio=0.0
        )
    weighted = sum(
        float(risk_miles.get(level.label, 0.0)) * int(level) for level in RiskLevel
    )
    # F02: full precision — the average is a ranking term; rounding it
    # (or the miles it derives from) before ranking flipped decisions
    # between routes that differ below display precision.
    return AverageRisk(
        average=weighted / known,
        known_miles=known,
        total_miles=total,
        coverage_ratio=known / total,
    )
