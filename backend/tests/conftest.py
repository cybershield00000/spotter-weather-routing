"""Shared test isolation (Batch B).

Geocoding now caches results in-process (F07) and the weather
client caches forecasts; clear both before every test so mocked
provider payloads never leak across tests.
"""

import pytest

from planner.routing import geocoding
from planner.weather import open_meteo


@pytest.fixture(autouse=True)
def _clear_provider_caches():
    geocoding.clear_geocode_cache()
    open_meteo.default_client.clear_cache()
    yield
    geocoding.clear_geocode_cache()
    open_meteo.default_client.clear_cache()
