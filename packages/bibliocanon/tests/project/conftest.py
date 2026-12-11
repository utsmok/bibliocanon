"""Clients for the fetch tests.

Settings name every credential field explicitly so the tests run the same
with and without the repository's ``.env`` exported.
"""

from collections.abc import AsyncIterator

import pytest

from bibliofabric.crossref import CrossrefClient, CrossrefSettings
from bibliofabric.nihreporter import NihReporterClient, NihReporterSettings
from bibliofabric.nsfawards import NsfAwardsClient, NsfAwardsSettings
from bibliofabric.openaire import OpenAireClient, OpenAireSettings
from bibliofabric.openalex import OpenAlexClient, OpenAlexSettings
from bibliofabric.ukrigtr import UkriGtrClient, UkriGtrSettings


def _fast(**overrides: object) -> dict:
    settings = {
        "max_requests_per_second": 1_000_000.0,
        "max_concurrency": 5,
        "max_retries": 0,
        "timeout": 5.0,
    }
    settings.update(overrides)
    return settings


@pytest.fixture
async def openalex_client() -> AsyncIterator[OpenAlexClient]:
    settings = OpenAlexSettings(_env_file=None, api_key=None, **_fast())
    async with OpenAlexClient(settings=settings) as client:
        yield client


@pytest.fixture
async def openaire_client() -> AsyncIterator[OpenAireClient]:
    settings = OpenAireSettings(
        _env_file=None,
        client_id=None,
        client_secret=None,
        refresh_token=None,
        **_fast(),
    )
    async with OpenAireClient(settings=settings) as client:
        yield client


@pytest.fixture
async def nihreporter_client() -> AsyncIterator[NihReporterClient]:
    settings = NihReporterSettings(_env_file=None, **_fast())
    async with NihReporterClient(settings=settings) as client:
        yield client


@pytest.fixture
async def ukrigtr_client() -> AsyncIterator[UkriGtrClient]:
    settings = UkriGtrSettings(_env_file=None, **_fast())
    async with UkriGtrClient(settings=settings) as client:
        yield client


@pytest.fixture
async def nsfawards_client() -> AsyncIterator[NsfAwardsClient]:
    settings = NsfAwardsSettings(_env_file=None, **_fast())
    async with NsfAwardsClient(settings=settings) as client:
        yield client


@pytest.fixture
async def crossref_client() -> AsyncIterator[CrossrefClient]:
    settings = CrossrefSettings(_env_file=None, mailto=None, plus_token=None, **_fast())
    async with CrossrefClient(settings=settings) as client:
        yield client
