"""Recommendation engine (Phase 6, tasks 051-055).

Ranking is strictly lexicographic per the official order (task 051):
fewest Severe miles -> fewest High miles -> lowest average risk ->
shortest travel time. No weighted-score substitution.

Eligibility (tasks 052-053, docs/DECISIONS.md D3/D4): a route is
eligible for a safe recommendation only when (a) no checkpoint is
No Travel and (b) weather coverage is complete (no Unknown
checkpoints/miles). If no route is eligible, the recommendation is
None with a postpone/replan message — the least-bad route is never
presented as safe.

Pure functions only: inputs are plain values, no Django/network.
"""

from dataclasses import dataclass, field

from planner.risk.engine import RiskLevel, compute_average_risk, compute_risk_miles

POSTPONE_MESSAGE = (
    'No route can be recommended as safe for this departure. '
    'Postpone the trip or replan with a different departure time or load.'
)


@dataclass
class RouteSummary:
    """Per-route comparison model (task 055), kept for ALL routes."""

    route_id: str
    distance_miles: float
    duration_seconds: float
    risk_miles: dict
    average_risk: float | None
    average_known_miles: float
    average_coverage_ratio: float | None
    eligible: bool
    eligibility_reasons: list = field(default_factory=list)
    has_no_travel: bool = False
    checkpoint_count: int = 0
    known_checkpoint_count: int = 0

    @property
    def severe_miles(self):
        return float(self.risk_miles.get(RiskLevel.SEVERE.label, 0.0))

    @property
    def high_miles(self):
        return float(self.risk_miles.get(RiskLevel.HIGH.label, 0.0))

    @property
    def unknown_miles(self):
        return float(self.risk_miles.get('unknown', 0.0))

    @property
    def no_travel_miles(self):
        return float(self.risk_miles.get(RiskLevel.NO_TRAVEL.label, 0.0))


def summarize_route(route_id, distance_miles, duration_seconds, checkpoint_risks):
    """Build a RouteSummary from per-checkpoint risks (task 055).

    ``checkpoint_risks`` is an ordered list of (distance_miles,
    CheckpointRisk) pairs. Eligibility is decided here (052/053) so
    every consumer sees the same policy.
    """
    points = [(dist, risk.level) for dist, risk in checkpoint_risks]
    risk_miles = compute_risk_miles(points)
    average = compute_average_risk(risk_miles)

    has_no_travel = any(risk.level == RiskLevel.NO_TRAVEL for _d, risk in checkpoint_risks)
    known_count = sum(1 for _d, risk in checkpoint_risks if risk.level is not None)
    total_count = len(checkpoint_risks)
    reasons = []
    if has_no_travel:
        reasons.append('Contains a No Travel checkpoint; not eligible for safe travel.')
    if known_count < total_count:
        reasons.append(
            f'Weather is missing for {total_count - known_count} of {total_count} '
            'checkpoints; incomplete routes are never treated as safe.'
        )
    if total_count == 0:
        reasons.append('No checkpoints were sampled for this route.')
    return RouteSummary(
        route_id=route_id,
        distance_miles=float(distance_miles),
        duration_seconds=float(duration_seconds),
        risk_miles=risk_miles,
        average_risk=average.average,
        average_known_miles=average.known_miles,
        average_coverage_ratio=average.coverage_ratio,
        eligible=not reasons,
        eligibility_reasons=reasons,
        has_no_travel=has_no_travel,
        checkpoint_count=total_count,
        known_checkpoint_count=known_count,
    )


def rank_key(summary):
    """Lexicographic ranking key (task 051), ascending = better.

    Eligible routes always have full coverage, so average_risk is
    defined; the infinity guard only protects degenerate zero-length
    routes. Sorting is stable, so exact ties keep provider order.
    """
    average = summary.average_risk
    return (
        summary.severe_miles,
        summary.high_miles,
        average if average is not None else float('inf'),
        summary.duration_seconds,
    )


def rank_routes(summaries):
    """Eligible summaries in recommendation order (task 051)."""
    return sorted((s for s in summaries if s.eligible), key=rank_key)


def _duration_text(seconds):
    total_minutes = int(round(float(seconds) / 60.0))
    hours, minutes = divmod(total_minutes, 60)
    return f'{hours}h {minutes:02d}m'


def _miles_text(value):
    return f'{float(value):,.2f}'


def _describe(summary):
    average = (
        f'{summary.average_risk:.2f}' if summary.average_risk is not None else 'unknown'
    )
    return (
        f'{_miles_text(summary.severe_miles)} severe miles, '
        f'{_miles_text(summary.high_miles)} high miles, '
        f'average risk {average}, travel time {_duration_text(summary.duration_seconds)}'
    )


def route_label(summaries, summary):
    """User-facing label ('Route A', 'Route B', …) from the route's
    position in the response list — the same mapping the frontend
    uses for cards and map popups. The stable API id (route-1, …)
    stays the identity; only display text uses letters."""
    for index, candidate in enumerate(summaries):
        if candidate.route_id == summary.route_id:
            if index < 26:
                return f'Route {chr(65 + index)}'
            break
    return f'Route {summary.route_id}'


_RANK_FIELDS = (
    ('Severe miles', lambda s: s.severe_miles, _miles_text),
    ('High miles', lambda s: s.high_miles, _miles_text),
    (
        'average risk',
        lambda s: s.average_risk if s.average_risk is not None else float('inf'),
        lambda v: f'{v:.2f}' if v != float('inf') else 'unknown',
    ),
    ('travel time', lambda s: s.duration_seconds, _duration_text),
)


def _differentiating_criterion(summaries, winner):
    """Short, data-computed reason the winner won: the first ranking
    field (official lexicographic order) on which the winner differs
    from the runner-up eligible route. Returns None when there is no
    eligible runner-up to compare against."""
    ranked = rank_routes(summaries)
    if len(ranked) < 2 or ranked[0].route_id != winner.route_id:
        return None
    runner_up = ranked[1]
    winner_label = route_label(summaries, winner)
    runner_label = route_label(summaries, runner_up)
    tied = []
    for name, value_of, format_value in _RANK_FIELDS:
        winner_value = value_of(winner)
        runner_value = value_of(runner_up)
        if winner_value == runner_value:
            tied.append(f'{name} ({format_value(winner_value)})')
            continue
        if name == 'travel time':
            decision = (
                f'{winner_label} wins on shortest travel time '
                f'({format_value(winner_value)} vs {runner_label} '
                f'{format_value(runner_value)})'
            )
        else:
            comparison = 'lowest' if name == 'average risk' else 'fewest'
            decision = (
                f'{winner_label} wins on {comparison} {name} '
                f'({format_value(winner_value)} vs {runner_label} '
                f'{format_value(runner_value)})'
            )
        if tied:
            return (
                f'{winner_label} and {runner_label} tie on '
                f'{", ".join(tied)}; {decision}.'
            )
        return f'{decision}.'
    return (
        f'{winner_label} and {runner_label} tie on every ranking field; {winner_label} '
        'is first in provider order.'
    )


def build_recommendation_summary(summaries, recommended_route_id):
    """Concise decision text for the UI, using the same ranking as the API.

    The full explanation remains available for the numeric breakdown.
    A single returned/eligible route is identified explicitly because
    it cannot establish a comparison against another eligible option.
    """
    if not summaries:
        return 'No routes were returned, so no comparison is available.'
    winner = next(
        (summary for summary in summaries if summary.route_id == recommended_route_id),
        None,
    )
    if winner is None or not winner.eligible:
        return (
            'No route meets the recommendation criteria. Review the '
            'No Travel and missing-weather notices before replanning.'
        )
    label = route_label(summaries, winner)
    if len(summaries) == 1:
        return (
            f'{label} is the only route returned. Its weather data meets '
            'the recommendation criteria, but no alternative route is available to compare.'
        )
    criterion = _differentiating_criterion(summaries, winner)
    if criterion:
        return criterion
    return (
        f'{label} is the only route eligible for recommendation. '
        'The other routes contain No Travel conditions or missing weather.'
    )


def build_explanation(summaries, recommended):
    """Data-derived recommendation explanation (task 054).

    Every number comes from the actual summaries; nothing is static
    text that could contradict the ranking. ``recommended`` is the
    winning RouteSummary or None.
    """
    if not summaries:
        return 'No routes were returned, so no recommendation can be made.'
    if recommended is None:
        parts = [POSTPONE_MESSAGE]
        for summary in summaries:
            reasons = ' '.join(summary.eligibility_reasons)
            parts.append(
                f'{route_label(summaries, summary)} is ineligible: '
                f'{reasons or "The recommendation criteria are not met."}'
            )
        return ' '.join(parts)

    parts = [
        f'{route_label(summaries, recommended)} is recommended: '
        f'{_describe(recommended)}.'
    ]
    criterion = _differentiating_criterion(summaries, recommended)
    if criterion:
        parts.append(criterion)
    for other in summaries:
        if other.route_id == recommended.route_id:
            continue
        if not other.eligible:
            reason = (
                'contains a No Travel checkpoint'
                if other.has_no_travel
                else 'has incomplete weather coverage'
            )
            parts.append(f'{route_label(summaries, other)} is ineligible ({reason}).')
        else:
            parts.append(f'{route_label(summaries, other)} has {_describe(other)}.')
    if len(summaries) == 1:
        parts.append('It is the only route returned by the routing provider.')
    return ' '.join(parts)


def recommend(summaries):
    """Return (recommended_route_id | None, explanation) (tasks 051-054)."""
    ranked = rank_routes(summaries)
    winner = ranked[0] if ranked else None
    return (winner.route_id if winner else None), build_explanation(summaries, winner)
