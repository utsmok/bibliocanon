"""Fetch-layer tests: request shapes, batching, and the 404-is-no-answer rule."""

import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from bibliofabric import APIError, WithheldError
from bibliofabric.crossref import CrossrefClient, CrossrefSettings
from bibliofabric.doaj import DoajClient, DoajSettings
from bibliofabric.issn import IssnClient, IssnLRecord, IssnRecord, IssnSettings
from bibliofabric.openalex import OpenAlexClient, OpenAlexSettings
from bibliofabric.wikidata import WikidataClient, WikidataSettings

from bibliocanon.adapters.venue.doaj import doaj_venue
from bibliocanon.model import Pid
from bibliocanon.sources.venue import (
    _fetch_crossref,
    _fetch_doaj,
    _fetch_issn,
    _fetch_jufo,
    _fetch_openalex,
    _fetch_wikidata,
)
from bibliocanon.venue import VenueFacts

FIXTURES = Path(__file__).parent.parent / "fixtures" / "venue"
TIMEOUT = 5.0


def load(kind: str, name: str) -> Any:
    return json.loads((FIXTURES / kind / f"{name}.json").read_text())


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


async def test_issn_fetch_returns_record_and_cluster(httpx_mock) -> None:
    payload = load("issn", "0028-0836")
    httpx_mock.add_response(json=payload["record"])
    httpx_mock.add_response(json=payload["issn_l"])
    async with IssnClient(settings=settings(IssnSettings)) as client:
        fetched = await _fetch_issn(client, [pid("issn:0028-0836")], TIMEOUT)
    assert fetched.errors == {}
    assert len(httpx_mock.get_requests()) == 2
    pairs = fetched.found[pid("issn:0028-0836")]
    assert len(pairs) == 1
    assert pairs[0].record.issn == "0028-0836"
    assert pairs[0].cluster is not None


async def test_issn_missing_record_is_no_answer_not_an_error(httpx_mock) -> None:
    httpx_mock.add_response(status_code=404)
    async with IssnClient(settings=settings(IssnSettings)) as client:
        fetched = await _fetch_issn(client, [pid("issn:0000-0000")], TIMEOUT)
    assert fetched.found == {}
    assert fetched.errors == {}


async def test_issn_missing_issn_l_keeps_the_record(httpx_mock) -> None:
    payload = load("issn", "0028-0836")
    httpx_mock.add_response(json=payload["record"])
    # The ISSN-L miss and the client's record-route fallback both 404.
    httpx_mock.add_response(status_code=404)
    httpx_mock.add_response(status_code=404)
    async with IssnClient(settings=settings(IssnSettings)) as client:
        fetched = await _fetch_issn(client, [pid("issn:0028-0836")], TIMEOUT)
    assert fetched.errors == {}
    [pair] = fetched.found[pid("issn:0028-0836")]
    assert pair.record.issn == "0028-0836"
    assert pair.cluster is None


async def test_issn_withheld_answer_is_a_failure() -> None:
    async def withheld(value: str) -> Any:
        raise WithheldError("The Portal withholds the record.")

    async def empty_cluster(value: str) -> Any:
        return SimpleNamespace(has_part=[])

    async def record(value: str) -> Any:
        return SimpleNamespace(issn_l=None)

    # The record node of an ISSN-L cluster is withheld.
    client: Any = SimpleNamespace(
        records=SimpleNamespace(get=withheld), issn_l=SimpleNamespace(get=empty_cluster)
    )
    fetched = await _fetch_issn(client, [pid("issnl:0028-0836")], TIMEOUT)
    assert fetched.found == {}
    [error] = fetched.errors.values()
    assert isinstance(error, WithheldError)

    # The ISSN-L of a served record is withheld.
    client: Any = SimpleNamespace(
        records=SimpleNamespace(get=record), issn_l=SimpleNamespace(get=withheld)
    )
    fetched = await _fetch_issn(client, [pid("issn:0028-0836")], TIMEOUT)
    assert fetched.found == {}
    [error] = fetched.errors.values()
    assert isinstance(error, WithheldError)


async def test_jufo_withheld_channel_is_a_failure() -> None:
    async def withheld(value: str) -> Any:
        raise WithheldError("JUFO withholds the channel.")

    async def hits(value: str) -> list[Any]:
        return [SimpleNamespace(jufo_id="123")]

    client: Any = SimpleNamespace(
        journals=SimpleNamespace(by_issn=hits), channels=SimpleNamespace(get=withheld)
    )
    fetched = await _fetch_jufo(client, [pid("issn:0028-0836")], TIMEOUT)
    assert fetched.found == {}
    [error] = fetched.errors.values()
    assert isinstance(error, WithheldError)


async def test_issn_server_error_is_reported_not_swallowed(httpx_mock) -> None:
    httpx_mock.add_response(status_code=500)
    async with IssnClient(settings=settings(IssnSettings)) as client:
        fetched = await _fetch_issn(client, [pid("issn:0028-0836")], TIMEOUT)
    assert fetched.found == {}
    [error] = fetched.errors.values()
    assert isinstance(error, APIError)


async def test_issn_l_server_error_is_reported_not_swallowed(httpx_mock) -> None:
    payload = load("issn", "0028-0836")
    httpx_mock.add_response(json=payload["record"])
    httpx_mock.add_response(status_code=500)
    async with IssnClient(settings=settings(IssnSettings)) as client:
        fetched = await _fetch_issn(client, [pid("issn:0028-0836")], TIMEOUT)
    assert fetched.found == {}
    [error] = fetched.errors.values()
    assert isinstance(error, APIError)


async def test_crossref_404_is_no_answer_not_a_crash(httpx_mock) -> None:
    httpx_mock.add_response(status_code=404)
    async with CrossrefClient(settings=settings(CrossrefSettings)) as client:
        fetched = await _fetch_crossref(client, [pid("issn:2331-8422")], TIMEOUT)
    assert fetched.found == {}
    assert fetched.errors == {}


async def test_doaj_fetch_returns_the_journal(httpx_mock) -> None:
    journal = load("doaj", "2041-1723")
    httpx_mock.add_response(json={"results": [journal]})
    async with DoajClient(settings=settings(DoajSettings)) as client:
        fetched = await _fetch_doaj(client, [pid("issn:2041-1723")], TIMEOUT)
    assert fetched.errors == {}
    models = fetched.found[pid("issn:2041-1723")]
    assert models[0].title == "Nature Communications"


async def test_doaj_chargeless_journal_declares_no_apc(httpx_mock) -> None:
    journal = load("doaj", "2041-1723")
    journal["bibjson"]["apc"] = {"has_apc": False, "max": []}
    journal["bibjson"]["license"] = [
        {"type": "CC BY", "url": "https://creativecommons.org/licenses/by/4.0/"}
    ]
    httpx_mock.add_response(json={"results": [journal]})
    async with DoajClient(settings=settings(DoajSettings)) as client:
        fetched = await _fetch_doaj(client, [pid("issn:2041-1723")], TIMEOUT)
    facts = doaj_venue(
        fetched.found[pid("issn:2041-1723")][0], fetched_at=datetime(2026, 1, 1)
    ).facts
    assert isinstance(facts, VenueFacts)
    assert facts.apc is None
    assert facts.has_apc is False
    # The versioned URL wins over the versionless label, so the SPDX id stays.
    assert facts.licenses is not None
    assert [license.spdx for license in facts.licenses] == ["CC-BY-4.0"]


async def test_openalex_fetch_batches_sources_and_hosts(httpx_mock) -> None:
    payload = load("openalex", "1476-4687")
    root = {
        "id": "https://openalex.org/P4310319965",
        "display_name": "Springer Nature",
        "ids": {
            "openalex": "https://openalex.org/P4310319965",
            "ror": "https://ror.org/0117jxy09",
        },
        "lineage": ["https://openalex.org/P4310319965"],
    }
    httpx_mock.add_response(json={"results": [payload["source"]]})
    httpx_mock.add_response(json={"results": [payload["host"]]})
    httpx_mock.add_response(json={"results": [root]})
    async with OpenAlexClient(
        settings=settings(OpenAlexSettings, api_key=None)
    ) as client:
        fetched = await _fetch_openalex(client, [pid("issn:1476-4687")], TIMEOUT)
    assert fetched.errors == {}
    pair = fetched.found[pid("issn:1476-4687")][0]
    # The publisher is the lineage root, not the imprint host.
    assert pair.host is not None
    assert pair.host.name == "Springer Nature"
    assert pair.host.ror == "0117jxy09"
    paths = [str(request.url.path) for request in httpx_mock.get_requests()]
    assert paths == ["/sources", "/publishers", "/publishers"]


async def test_openalex_host_without_resolvable_root_keeps_the_host(httpx_mock) -> None:
    payload = load("openalex", "1476-4687")
    httpx_mock.add_response(json={"results": [payload["source"]]})
    httpx_mock.add_response(json={"results": [payload["host"]]})
    httpx_mock.add_response(json={"results": []})
    async with OpenAlexClient(
        settings=settings(OpenAlexSettings, api_key=None)
    ) as client:
        fetched = await _fetch_openalex(client, [pid("issn:1476-4687")], TIMEOUT)
    pair = fetched.found[pid("issn:1476-4687")][0]
    assert pair.host is not None
    assert pair.host.name == "Nature Portfolio"
    assert pair.host.ror == "03dsk4d59"


async def test_wikidata_fetch_keys_rows_by_issn(httpx_mock) -> None:
    rows = load("wikidata", "0003-9276") + load("wikidata", "0302-8933")
    httpx_mock.add_response(
        json={"head": {"vars": ["issn"]}, "results": {"bindings": rows}}
    )
    async with WikidataClient(settings=settings(WikidataSettings)) as client:
        fetched = await _fetch_wikidata(
            client, [pid("issn:0003-9276"), pid("issn:0302-8933")], TIMEOUT
        )
    assert fetched.errors == {}
    assert len(fetched.found) == 2
    assert len(fetched.found[pid("issn:0003-9276")]) == 1


@pytest.mark.parametrize("name", ["0028-0836", "2041-1723", "0302-8933"])
def test_fixtures_parse_as_models(name: str) -> None:
    """Every captured fixture round-trips through the typed client model."""
    payload = load("issn", name)
    assert IssnRecord.model_validate(payload["record"]).issn == name
    if payload["issn_l"] is not None:
        assert IssnLRecord.model_validate(payload["issn_l"]).issn_l is not None


def ror_page(record_id: str, external_ids: list | None = None) -> dict:
    """One ROR search page with exactly one matching organization."""
    return {
        "items": [
            {
                "id": f"https://ror.org/{record_id}",
                "names": [
                    {
                        "lang": None,
                        "types": ["ror_display", "label"],
                        "value": record_id,
                    }
                ],
                "types": ["company"],
                "status": "active",
                "domains": [],
                "links": [],
                "locations": [],
                "external_ids": external_ids
                or [{"type": "wikidata", "all": ["Q180419"]}],
                "relationships": [],
                "admin": {
                    "created": {"date": "2018-11-14", "schema_version": "1.0"},
                    "last_modified": {"date": "2026-07-20", "schema_version": "2.1"},
                },
            }
        ],
        "number_of_results": 1,
        "meta": {"types": [], "countries": [], "continents": [], "statuses": []},
    }


async def fetch_nature_with_root(httpx_mock, root: dict, *extra: dict):
    payload = load("openalex", "1476-4687")
    httpx_mock.add_response(json={"results": [payload["source"]]})
    httpx_mock.add_response(json={"results": [payload["host"]]})
    httpx_mock.add_response(json={"results": [root]})
    for response in extra:
        httpx_mock.add_response(json=response)
    async with OpenAlexClient(
        settings=settings(OpenAlexSettings, api_key=None)
    ) as client:
        return await _fetch_openalex(client, [pid("issn:1476-4687")], TIMEOUT)
