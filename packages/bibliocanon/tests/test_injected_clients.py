"""Resolver and Canon with per-source clients or client factories (#4)."""

import json
import re
from pathlib import Path
from typing import Any

from bibliofabric.crossref import CrossrefClient, CrossrefSettings
from bibliofabric.doi import DoiClient, DoiSettings
from pytest_httpx import HTTPXMock

from bibliocanon import Canon, EntityKind, Store, Work
from bibliocanon.model import Pid
from bibliocanon.resolver import Resolver

FIXTURES = Path(__file__).parent / "fixtures" / "work"
CROSSREF_DOI = "10.1002/adma.201806590"
CROSSREF_URL = re.compile(r"https://api\.crossref\.org/.*")
RA_URL = re.compile(r"https://doi\.org/ra/.*")


def _fixture(path: str) -> dict:
    return json.loads((FIXTURES / path).read_text())


def settings(cls, **extra):
    base = {
        "_env_file": None,
        "user_agent": None,
        "max_requests_per_second": None,
        "rate_limits": {},
        "max_concurrency": 8,
        "max_retries": 0,
    }
    return cls(**{**base, **extra})


def pid(text: str) -> Pid:
    built = Pid.of(*text.split(":", 1))
    assert built is not None
    return built


def _mock_crossref(httpx_mock: HTTPXMock, *, with_agency: bool) -> None:
    if with_agency:
        httpx_mock.add_response(
            url=RA_URL, json=[{"DOI": CROSSREF_DOI, "RA": "Crossref"}], is_reusable=True
        )
    httpx_mock.add_response(
        url=CROSSREF_URL,
        json=_fixture("crossref/adma-funders-jats-abstract.json"),
        is_reusable=True,
    )


async def test_resolver_uses_an_injected_client_and_leaves_it_open(
    httpx_mock: HTTPXMock,
) -> None:
    _mock_crossref(httpx_mock, with_agency=False)
    injected = CrossrefClient(settings=settings(CrossrefSettings))
    resolver = Resolver(
        EntityKind.WORK,
        sources=["crossref"],
        route_by_agency=False,
        clients={"crossref": injected},
    )

    try:
        [result] = await resolver.resolve([pid(f"doi:{CROSSREF_DOI}")])
        assert isinstance(result.entity, Work)
        # A second run over the same client still works: the resolver never
        # closed what the caller injected.
        [again] = await resolver.resolve([pid(f"doi:{CROSSREF_DOI}")])
        assert isinstance(again.entity, Work)
    finally:
        await injected.aclose()


async def test_resolver_builds_and_closes_factory_clients_per_ask(
    httpx_mock: HTTPXMock,
) -> None:
    _mock_crossref(httpx_mock, with_agency=False)
    built: list[CrossrefClient] = []

    def factory() -> CrossrefClient:
        client = CrossrefClient(settings=settings(CrossrefSettings))
        built.append(client)
        return client

    resolver = Resolver(
        EntityKind.WORK,
        sources=["crossref"],
        route_by_agency=False,
        clients={"crossref": factory},
    )
    await resolver.resolve([pid(f"doi:{CROSSREF_DOI}")])
    assert len(built) == 1
    await resolver.resolve([pid(f"doi:{CROSSREF_DOI}")])
    assert len(built) == 2
    # The ask's client is closed, as with the default spec.client().
    assert built[0]._http_client.is_closed
    await built[1].aclose()


async def test_canon_passes_clients_through_to_the_resolver(
    httpx_mock: HTTPXMock,
) -> None:
    _mock_crossref(httpx_mock, with_agency=True)
    injected = CrossrefClient(settings=settings(CrossrefSettings))
    canon = Canon(
        sources={EntityKind.WORK: ["crossref"]}, clients={"crossref": injected}
    )

    try:
        with Store() as store:
            canon.store = store
            [result] = await canon.works([CROSSREF_DOI])
            assert isinstance(result.entity, Work)
            assert not injected._http_client.is_closed
    finally:
        await injected.aclose()


async def test_injected_client_keeps_its_listener_wiring(httpx_mock: HTTPXMock) -> None:
    _mock_crossref(httpx_mock, with_agency=False)
    injected = CrossrefClient(settings=settings(CrossrefSettings))
    with Store() as store:
        resolver = Resolver(
            EntityKind.WORK,
            sources=["crossref"],
            store=store,
            route_by_agency=False,
            clients={"crossref": injected},
        )
        try:
            [result] = await resolver.resolve([pid(f"doi:{CROSSREF_DOI}")])
            assert result.asks and result.asks[0].response_ids
        finally:
            await injected.aclose()


async def test_two_asks_on_one_injected_client_store_each_response_once(
    httpx_mock: HTTPXMock,
) -> None:
    _mock_crossref(httpx_mock, with_agency=False)
    injected = CrossrefClient(settings=settings(CrossrefSettings))
    with Store() as store:
        resolver = Resolver(
            EntityKind.WORK,
            sources=["crossref"],
            store=store,
            route_by_agency=False,
            clients={"crossref": injected},
        )
        try:
            await resolver.resolve([pid(f"doi:{CROSSREF_DOI}")])
            await resolver.resolve([pid(f"doi:{CROSSREF_DOI}")])
            rows = list(store._db.execute("SELECT method, url, status FROM responses"))
            # The second ask ran on a client without the first ask's capture
            # listener, so every response is stored once, not duplicated.
            assert len(rows) == len(httpx_mock.get_requests())
            assert injected._response_listeners == []
        finally:
            await injected.aclose()


async def test_agency_lookup_uses_an_injected_doi_client(
    httpx_mock: HTTPXMock,
) -> None:
    _mock_crossref(httpx_mock, with_agency=True)
    doi_client = DoiClient(settings=settings(DoiSettings))
    agency_requests: list[Any] = []
    doi_client.add_response_listener(agency_requests.append)
    resolver = Resolver(
        EntityKind.WORK, sources=["crossref"], clients={"doi.org": doi_client}
    )
    try:
        [result] = await resolver.resolve([pid(f"doi:{CROSSREF_DOI}")])
        assert result.routing == "agency"
        # The registration-agency lookup ran on the injected client, not on
        # a client the resolver built.
        assert agency_requests
        assert all("doi.org/ra" in str(request.url) for request in agency_requests)
    finally:
        await doi_client.aclose()
