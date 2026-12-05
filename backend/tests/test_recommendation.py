"""Phase 6 tests: lexicographic ranking, eligibility, explanation (051-055).

Scenarios mirror step 077: faster-but-more-severe loses; ties broken
by High miles, then average risk, then travel time; No Travel and
incomplete-data routes are ineligible.
"""

from planner.risk.engine import CheckpointRisk, RiskLevel
from planner.risk.recommendation import (
    build_explanation,
    build_recommendation_summary,
    rank_routes,
    recommend,
    summarize_route,
)

LOW = RiskLevel.LOW
MODERATE = RiskLevel.MODERATE
HIGH = RiskLevel.HIGH
SEVERE = RiskLevel.SEVERE
NO_TRAVEL = RiskLevel.NO_TRAVEL


def _risk(level):
    return CheckpointRisk(level=level, reasons=[], components={})


def _summary(route_id, levels, duration=3600.0, step=25.0):
    """Summary from checkpoint levels at 0, step, 2*step, ... miles."""
    pairs = [(i * step, _risk(level)) for i, level in enumerate(levels)]
    total = (len(levels) - 1) * step if len(levels) > 1 else 0.0
    return summarize_route(route_id, total, duration, pairs)


# --- 051 lexicographic ranking ---

def test_fewer_severe_miles_wins_even_when_slower():
    fast_severe = _summary('route-1', [LOW, SEVERE, SEVERE, LOW], duration=3600)
    slow_safe = _summary('route-2', [LOW, LOW, LOW, LOW], duration=7200)
    assert fast_severe.severe_miles > 0
    ranked = rank_routes([fast_severe, slow_safe])
    assert ranked[0].route_id == 'route-2'


def test_high_miles_break_severe_tie():
    more_high = _summary('route-1', [LOW, HIGH, HIGH, LOW], duration=3600)
    less_high = _summary('route-2', [LOW, HIGH, LOW, LOW], duration=3600)
    assert more_high.severe_miles == less_high.severe_miles == 0
    assert rank_routes([more_high, less_high])[0].route_id == 'route-2'


def test_average_risk_breaks_high_tie():
    # Same severe (0) and high (0) miles; moderate miles differ -> average differs.
    more_moderate = _summary('route-1', [MODERATE, MODERATE, LOW, LOW], duration=3600)
    less_moderate = _summary('route-2', [LOW, LOW, LOW, LOW], duration=3600)
    assert more_moderate.high_miles == less_moderate.high_miles == 0
    assert more_moderate.average_risk > less_moderate.average_risk
    assert rank_routes([more_moderate, less_moderate])[0].route_id == 'route-2'


def test_travel_time_breaks_full_risk_tie():
    slow = _summary('route-1', [LOW, LOW, LOW], duration=7200)
    fast = _summary('route-2', [LOW, LOW, LOW], duration=3600)
    assert rank_routes([slow, fast])[0].route_id == 'route-2'


def test_exact_tie_keeps_provider_order():
    first = _summary('route-1', [LOW, LOW, LOW], duration=3600)
    second = _summary('route-2', [LOW, LOW, LOW], duration=3600)
    assert rank_routes([first, second])[0].route_id == 'route-1'
    assert rank_routes([second, first])[0].route_id == 'route-2'


# --- 052 No Travel eligibility ---

def test_no_travel_route_ineligible_even_if_otherwise_best():
    no_travel = _summary('route-1', [LOW, NO_TRAVEL, LOW], duration=1800)
    safe = _summary('route-2', [HIGH, HIGH, HIGH], duration=7200)
    assert no_travel.eligible is False
    assert no_travel.has_no_travel is True
    recommended_id, _reason = recommend([no_travel, safe])
    assert recommended_id == 'route-2'


def test_all_no_travel_recommends_none_with_postpone_message():
    a = _summary('route-1', [NO_TRAVEL, LOW], duration=3600)
    b = _summary('route-2', [LOW, NO_TRAVEL], duration=3600)
    recommended_id, reason = recommend([a, b])
    assert recommended_id is None
    assert 'Postpone' in reason


# --- 053 incomplete data eligibility ---

def test_unknown_checkpoint_route_ineligible():
    incomplete = _summary('route-1', [LOW, None, LOW], duration=1800)
    complete = _summary('route-2', [MODERATE, MODERATE, MODERATE], duration=7200)
    assert incomplete.eligible is False
    assert incomplete.unknown_miles > 0
    recommended_id, _reason = recommend([incomplete, complete])
    assert recommended_id == 'route-2'


def test_all_incomplete_recommends_none():
    a = _summary('route-1', [None, None], duration=3600)
    recommended_id, reason = recommend([a])
    assert recommended_id is None
    assert 'Postpone' in reason


def test_eligible_route_has_no_reasons():
    summary = _summary('route-1', [LOW, MODERATE, HIGH], duration=3600)
    assert summary.eligible is True
    assert summary.eligibility_reasons == []


# --- 054 explanation from actual data ---

def test_explanation_cites_actual_numbers():
    winner = _summary('route-2', [LOW, LOW, LOW, LOW], duration=7200)
    loser = _summary('route-1', [LOW, SEVERE, SEVERE, LOW], duration=3600)
    text = build_explanation([loser, winner], winner)
    # User-facing labels come from list position (Route A/B), matching
    # the cards and map popups; API ids stay route-1/route-2.
    assert 'Route B is recommended' in text
    assert 'Route route-2' not in text
    assert '0.00 severe miles' in text
    # Loser severe miles: segments 0-25 Severe (higher endpoint), 25-50 Severe,
    # 50-75 Severe -> 75.00 severe miles must appear verbatim.
    assert '75.00 severe miles' in text
    assert '2h 00m' in text  # winner duration 7200s
    # First differentiating criterion: Severe miles decides here.
    assert 'Route B wins on fewest Severe miles (0.00 vs Route A 75.00)' in text


def test_explanation_marks_ineligible_routes():
    winner = _summary('route-1', [LOW, LOW], duration=3600)
    blocked = _summary('route-2', [NO_TRAVEL, LOW], duration=3600)
    text = build_explanation([winner, blocked], winner)
    assert 'Route B is ineligible (contains a No Travel checkpoint)' in text


def test_explanation_travel_time_tiebreak():
    # All risk fields tie (all Low): travel time must be named as the
    # deciding criterion, computed from the data.
    faster = _summary('route-1', [LOW, LOW, LOW], duration=2400)
    slower = _summary('route-2', [LOW, LOW, LOW], duration=2880)
    recommended_id, text = recommend([faster, slower])
    assert recommended_id == 'route-1'
    assert 'Route A is recommended' in text
    assert 'tie on Severe miles (0.00), High miles (0.00), average risk (0.00)' in text
    assert 'Route A wins on shortest travel time (0h 40m vs Route B 0h 48m)' in text


def test_explanation_single_route():
    only = _summary('route-1', [LOW, LOW], duration=3600)
    recommended_id, reason = recommend([only])
    assert recommended_id == 'route-1'
    assert 'only route' in reason


def test_explanation_no_routes():
    recommended_id, reason = recommend([])
    assert recommended_id is None
    assert 'No routes' in reason


def test_no_recommendation_explains_each_routes_actual_blocker():
    blocked = _summary('blocked', [NO_TRAVEL, LOW])
    incomplete = _summary('missing', [None, LOW])
    unsampled = _summary('unsampled', [])
    recommended_id, text = recommend([blocked, incomplete, unsampled])
    assert recommended_id is None
    assert 'Route A is ineligible: Contains a No Travel checkpoint' in text
    assert 'Route B is ineligible: Weather is missing for 1 of 2 checkpoints' in text
    assert 'Route C is ineligible: No checkpoints were sampled' in text


def test_compact_summary_compares_only_winner_and_runner_up():
    fastest = _summary('fast', [LOW, LOW, LOW], duration=2400)
    runner_up = _summary('slower', [LOW, LOW, LOW], duration=2880)
    severe = _summary('different-risk', [SEVERE, SEVERE, LOW], duration=1800)
    text = build_recommendation_summary([fastest, runner_up, severe], 'fast')
    assert 'Route A and Route B tie on' in text
    assert 'wins on shortest travel time' in text
    assert 'Eligible routes tie' not in text
    assert 'Route C' not in text


def test_compact_summary_does_not_imply_an_alternative_for_one_route():
    only = _summary('only', [LOW, LOW], duration=2400)
    text = build_recommendation_summary([only], 'only')
    assert 'Route A is the only route returned' in text
    assert 'no alternative route is available to compare' in text


def test_compact_summary_explains_only_eligible_route():
    blocked = _summary('blocked', [NO_TRAVEL, LOW])
    incomplete = _summary('missing', [None, LOW])
    eligible = _summary('eligible', [MODERATE, MODERATE])
    text = build_recommendation_summary([blocked, incomplete, eligible], 'eligible')
    assert 'Route C is the only route eligible' in text
    assert 'No Travel conditions or missing weather' in text


def test_compact_summary_uses_lowest_for_average_risk():
    moderate = _summary('first', [MODERATE, MODERATE, LOW])
    low = _summary('second', [LOW, LOW, LOW])
    text = build_recommendation_summary([moderate, low], 'second')
    assert 'Route B wins on lowest average risk' in text


def test_compact_summary_does_not_recommend_an_ineligible_route():
    incomplete = _summary('missing', [None, LOW])
    assert 'No route meets' in build_recommendation_summary([incomplete], None)
    assert 'No route meets' in build_recommendation_summary([incomplete], 'missing')


# --- 055 comparison model keeps all routes ---

def test_summary_carries_full_comparison_fields():
    summary = _summary('route-1', [LOW, HIGH, SEVERE, LOW], duration=5400)
    assert summary.distance_miles == 75.0
    assert summary.duration_seconds == 5400.0
    assert set(summary.risk_miles) == {
        'low', 'moderate', 'high', 'severe', 'no_travel', 'unknown',
    }
    assert sum(summary.risk_miles.values()) == 75.0
    assert summary.average_risk is not None
    assert summary.average_coverage_ratio == 1.0
    assert summary.checkpoint_count == 4
    assert summary.known_checkpoint_count == 4
