"""Risk package: pure risk engine + recommendation (Phases 5-6).

All risk logic lives here, in the backend only. Thresholds are
defined once in ``engine.py``; nothing else in the codebase may
re-state them.
"""

from planner.risk.engine import (
    UNKNOWN_LABEL,
    AverageRisk,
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
from planner.risk.recommendation import (
    RouteSummary,
    build_explanation,
    rank_key,
    rank_routes,
    recommend,
    summarize_route,
)

__all__ = [
    'UNKNOWN_LABEL',
    'AverageRisk',
    'CheckpointRisk',
    'RiskLevel',
    'RouteSummary',
    'build_explanation',
    'classify_rain',
    'classify_snow',
    'classify_wind',
    'compute_average_risk',
    'compute_risk_miles',
    'evaluate_checkpoint',
    'load_effect',
    'rank_key',
    'rank_routes',
    'recommend',
    'segment_risk',
    'summarize_route',
]
