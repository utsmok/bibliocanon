"""Fetch tests: each source retrieves its records through its live client
shape, with the transport swapped for a mock that replays captured payloads."""

import json
from pathlib import Path

import httpx
from bibliofabric._async.client import BaseApiClient

from bibliocanon.model import Pid
from bibliocanon.sources.project import SPECS

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "project"
TIMEOUT = 5.0


def fixture(source: str, name: str) -> dict:
    return json.loads((FIXTURES / source / f"{name}.json").read_text())


def spec(name: str):  # noqa: ANN201 - test helper
    return next(item for item in SPECS if item.name == name)


def mount(client: BaseApiClient, handler) -> None:  # noqa: ANN001
    """Swap the client's transport for a mock that answers from fixtures."""
    base_url = str(client._http_client.base_url)
    client._http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url=base_url
    )


def route(url: str) -> httpx.Response:
    """Return the captured payload that answers one request."""
    if "openalex.org/awards" in url or "openalex.org/funders/" in url:
        return httpx.Response(200, json=fixture("openalex", "search-ec-856619"))
    if "openaire.eu/graph/v4/projects" in url:
        return httpx.Response(200, json=fixture("openaire", "search-ec-856619"))
    if "api.reporter.nih.gov" in url:
        return httpx.Response(200, json=fixture("nihreporter", "search-r01ca258298"))
    if "gtr.ukri.org" in url:
        if "/projects" in url:
            return httpx.Response(200, json=fixture("ukrigtr", "search-mr-r00160x-1"))
        if "/funds" in url:
            return httpx.Response(200, json=fixture("ukrigtr", "funds"))
        if "/persons" in url:
            return httpx.Response(200, json=fixture("ukrigtr", "persons"))
        if "/organisations" in url:
            return httpx.Response(200, json=fixture("ukrigtr", "organisations"))
    if "api.nsf.gov" in url:
        return httpx.Response(200, json=fixture("nsfawards", "get-2138008"))
    raise AssertionError(f"unexpected request: {url}")


async def test_openalex_fetch_by_funder_and_award_id(openalex_client) -> None:  # noqa: ANN001
    mount(openalex_client, lambda request: route(str(request.url)))

    pid = Pid.of("award", "EC/856619")
    assert pid is not None
    fetched = await spec("openalex").fetch(openalex_client, [pid], TIMEOUT)

    assert list(fetched.found) == [pid]
    assert fetched.found[pid][0].id == "https://openalex.org/G7931441141"


async def test_openalex_fetch_by_grant_doi(openalex_client) -> None:  # noqa: ANN001
    mount(openalex_client, lambda request: route(str(request.url)))

    pid = Pid.of("doi", "10.3030/856619")
    assert pid is not None
    fetched = await spec("openalex").fetch(openalex_client, [pid], TIMEOUT)

    assert list(fetched.found) == [pid]
    assert fetched.found[pid][0].id == "https://openalex.org/G7931441141"


async def test_openaire_fetch_by_code(openaire_client) -> None:  # noqa: ANN001
    mount(openaire_client, lambda request: route(str(request.url)))

    pid = Pid.of("award", "EC/856619")
    assert pid is not None
    fetched = await spec("openaire").fetch(openaire_client, [pid], TIMEOUT)

    assert list(fetched.found) == [pid]
    assert fetched.found[pid][0].id == (
        "corda__h2020::1add62463db5aee52bebe5ab93044024"
    )


async def test_nihreporter_fetch_by_core_project_number(nihreporter_client) -> None:  # noqa: ANN001
    mount(nihreporter_client, lambda request: route(str(request.url)))

    pid = Pid.of("award", "NIH/R01CA258298")
    assert pid is not None
    fetched = await spec("nihreporter").fetch(nihreporter_client, [pid], TIMEOUT)

    assert list(fetched.found) == [pid]
    assert fetched.found[pid][0].core_project_num == "R01CA258298"


async def test_ukrigtr_fetch_by_grant_reference(ukrigtr_client) -> None:  # noqa: ANN001
    mount(ukrigtr_client, lambda request: route(str(request.url)))

    pid = Pid.of("award", "UKRI/MR/R00160X/1")
    assert pid is not None
    fetched = await spec("ukrigtr").fetch(ukrigtr_client, [pid], TIMEOUT)

    assert list(fetched.found) == [pid]
    assert fetched.found[pid][0].project.id == ("B32E79AA-FA7C-4BD9-8155-28B8DF4166FC")


async def test_nsfawards_fetch_by_award_id(nsfawards_client) -> None:  # noqa: ANN001
    mount(nsfawards_client, lambda request: route(str(request.url)))

    pid = Pid.of("award", "NSF/2138008")
    assert pid is not None
    fetched = await spec("nsfawards").fetch(nsfawards_client, [pid], TIMEOUT)

    assert list(fetched.found) == [pid]
    assert fetched.found[pid][0].id == "2138008"


async def test_nsfawards_empty_body_means_not_found(nsfawards_client) -> None:  # noqa: ANN001
    def handler(request: httpx.Request) -> httpx.Response:
        assert "/awards/2138008.json" in str(request.url)
        # An unknown id answers HTTP 200 with an empty award list.
        return httpx.Response(200, json={"response": {"award": []}})

    mount(nsfawards_client, handler)

    pid = Pid.of("award", "NSF/2138008")
    assert pid is not None
    # The client raises NotFoundError on the empty envelope; per_pid counts
    # that as no answer, so the pid is simply absent from ``found``.
    fetched = await spec("nsfawards").fetch(nsfawards_client, [pid], TIMEOUT)
    assert fetched.found == {}
    assert fetched.errors == {}
