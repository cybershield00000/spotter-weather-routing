"""API views for the planner app.

Phase 2 scope: health check and a validated (but not yet implemented)
plan endpoint. Route planning itself lands in Phase 3+; this stub never
returns fabricated route data.
"""

from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

ALLOWED_SAMPLING_INTERVALS = (10, 25, 50)


@api_view(['GET'])
def health(request):
    """GET /api/v1/health/ — liveness probe."""
    return Response({'status': 'ok'})


def _validate_plan_payload(data):
    """Return a dict of field -> error message (empty when valid)."""
    errors = {}
    if not isinstance(data, dict):
        return {'body': 'JSON object expected.'}

    for field in ('origin', 'destination', 'departure_at'):
        value = data.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            errors[field] = 'This field is required.'

    load_lb = data.get('load_lb')
    if load_lb is None:
        errors['load_lb'] = 'This field is required.'
    elif not isinstance(load_lb, (int, float)) or isinstance(load_lb, bool):
        errors['load_lb'] = 'Must be a number (pounds).'
    elif load_lb <= 0:
        errors['load_lb'] = 'Must be greater than 0.'

    interval = data.get('sampling_interval_miles', 25)
    if interval not in ALLOWED_SAMPLING_INTERVALS:
        errors['sampling_interval_miles'] = 'Must be one of 10, 25, 50.'

    return errors


@api_view(['POST'])
def plan(request):
    """POST /api/v1/plan/ — validate input; planning not implemented yet."""
    errors = _validate_plan_payload(request.data)
    if errors:
        return Response(
            {'error': {'code': 'validation_error', 'fields': errors}},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return Response(
        {
            'error': {
                'code': 'not_implemented',
                'message': 'Route planning is not implemented yet (Phase 3).',
            }
        },
        status=status.HTTP_501_NOT_IMPLEMENTED,
    )
