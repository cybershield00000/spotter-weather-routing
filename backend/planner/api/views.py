"""API views for the planner app (thin HTTP layer).

All planning logic lives in ``planner/services/planning.py``
(validate -> geocode -> routes -> sample -> weather -> risk -> rank).
These views only parse requests and map structured ``PlanError``s to
JSON responses — never stack traces (task 058).
"""

from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from planner.http_utils import Deadline
from planner.routing.geocoding import GeocodingError, geocode
from planner.services.planning import PlanError, plan_trip

# F08: the standalone geocode endpoint gets its own bounded budget.
GEOCODE_BUDGET_SECONDS = 20.0


@api_view(['GET'])
def health(request):
    """GET /api/v1/health/ — liveness probe."""
    return Response({'status': 'ok'})


MAX_GEOCODE_QUERY_LENGTH = 200


@api_view(['GET'])
def geocode_view(request):
    """GET /api/v1/geocode/?q=Dallas — candidate places for a query."""
    query = request.query_params.get('q', '')
    if not query.strip():
        return Response(
            {'error': {'code': 'validation_error', 'fields': {'q': 'This field is required.'}}},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if len(query) > MAX_GEOCODE_QUERY_LENGTH:
        return Response(
            {
                'error': {
                    'code': 'validation_error',
                    'fields': {
                        'q': f'Must be at most {MAX_GEOCODE_QUERY_LENGTH} characters.'
                    },
                }
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    try:
        candidates = geocode(query, deadline=Deadline(GEOCODE_BUDGET_SECONDS))
    except GeocodingError as exc:
        error = {'code': exc.code, 'message': str(exc)}
        if exc.retry_after_seconds is not None:
            error['retry_after_seconds'] = exc.retry_after_seconds
        return Response(
            {'error': error},
            status=status.HTTP_502_BAD_GATEWAY,
        )
    return Response({'query': query, 'candidates': candidates})


@api_view(['POST'])
def plan(request):
    """POST /api/v1/plan/ — full trip plan with risk + recommendation.

    Departures are computed in UTC; the optional
    ``departure_timezone`` (IANA name) interprets a naive
    ``departure_at`` and drives the ``*_local`` display fields.
    """
    try:
        result = plan_trip(request.data)
    except PlanError as exc:
        return Response(exc.to_dict(), status=exc.http_status)
    except Exception:  # last-resort guard: structured error, no traceback
        return Response(
            {
                'error': {
                    'code': 'internal_error',
                    'message': 'Unexpected server error while planning the trip.',
                }
            },
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    return Response(result)
