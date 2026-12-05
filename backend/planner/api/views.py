"""API views for the planner app (thin HTTP layer).

All planning logic lives in ``planner/services/planning.py``
(validate -> geocode -> routes -> sample -> weather -> risk -> rank).
These views only parse requests and map structured ``PlanError``s to
JSON responses — never stack traces (task 058).
"""

import logging
import uuid

from django.core.exceptions import RequestDataTooBig
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.exceptions import APIException
from rest_framework.response import Response

from planner.http_utils import Deadline
from planner.routing.geocoding import GeocodingError, geocode, geocoding_source
from planner.services.planning import PlanError, plan_trip

logger = logging.getLogger(__name__)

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
        provider = geocoding_source()
        candidates = geocode(query, deadline=Deadline(GEOCODE_BUDGET_SECONDS))
    except GeocodingError as exc:
        error = {'code': exc.code, 'message': str(exc)}
        if exc.retry_after_seconds is not None:
            error['retry_after_seconds'] = exc.retry_after_seconds
        return Response(
            {'error': error},
            status=status.HTTP_502_BAD_GATEWAY,
        )
    return Response({'query': query, 'provider': provider, 'candidates': candidates})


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
    except RequestDataTooBig:
        # F15: body over DATA_UPLOAD_MAX_MEMORY_SIZE (1 MiB, kept).
        # Raised while DRF reads request.data, before any planning.
        return Response(
            {
                'error': {
                    'code': 'request_too_large',
                    'message': 'Request body exceeds the 1 MiB limit.',
                }
            },
            status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )
    except APIException as exc:
        # F15: preserve DRF's own status codes (malformed JSON -> 400
        # ParseError, unsupported media type -> 415, ...) instead of
        # collapsing client errors into 500. Only DRF's generic detail
        # is echoed — never the request payload.
        return Response(
            {
                'error': {
                    'code': exc.default_code,
                    'message': str(exc.detail),
                }
            },
            status=exc.status_code,
        )
    except Exception:  # last-resort guard: structured error, no traceback
        request_id = uuid.uuid4().hex
        logger.exception(
            'Unexpected error while planning trip (request_id=%s)', request_id
        )
        return Response(
            {
                'error': {
                    'code': 'internal_error',
                    'message': 'Unexpected server error while planning the trip.',
                    'request_id': request_id,
                }
            },
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    return Response(result)
