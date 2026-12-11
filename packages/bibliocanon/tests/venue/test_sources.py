"""Fetch-layer tests: request shapes, batching, and the 404-is-no-answer rule."""

import json
from pathlib import Path
from typing import Any

import pytest

from bibliocanon.model import Pid
from bibliocanon.sources.venue import (
    _fetch_crossref,
    _fetch_doaj,
    _fetch_issn,
    _fetch_openalex,
    _fetch_wikidata,
)
from bibliofabric.crossref import CrossrefClient, CrossrefSettings
from bibliofabric.doaj import DoajClient, DoajSettings
from bibliofabric.issn import IssnClient, IssnLRecord, IssnRecord, IssnSettings
from bibliofabric.openalex import OpenAlexClient, OpenAlexSettings
from bibliofabric.wikidata import WikidataClient, WikidataSettings

FIXTURES = Path(__file__).parent.parent / "fixtures" / "venue"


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
        fetched = await _fetch_issn(client, [pid("issn:0028-0836")])
    assert fetched.errors == {}
    assert len(httpx_mock.get_requests()) == 2
    pairs = fetched.found[pid("issn:0028-0836")]
    assert len(pairs) == 1
    assert pairs[0].record.issn == "0028-0836"
    assert pairs[0].cluster is not None


async def test_crossref_404_is_no_answer_not_a_crash(httpx_mock) -> None:
    httpx_mock.add_response(status_code=404)
    async with CrossrefClient(settings=settings(CrossrefSettings)) as client:
        fetched = await _fetch_crossref(client, [pid("issn:2331-8422")])
    assert fetched.found == {}
    assert fetched.errors == {}


async def test_doaj_fetch_returns_the_journal(httpx_mock) -> None:
    journal = load("doaj", "2041-1723")
    httpx_mock.add_response(json={"results": [journal]})
    async with DoajClient(settings=settings(DoajSettings)) as client:
        fetched = await _fetch_doaj(client, [pid("issn:2041-1723")])
    assert fetched.errors == {}
    models = fetched.found[pid("issn:2041-1723")]
    assert models[0].title == "Nature Communications"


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
        fetched = await _fetch_openalex(client, [pid("issn:1476-4687")])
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
        fetched = await _fetch_openalex(client, [pid("issn:1476-4687")])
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
            client, [pid("issn:0003-9276"), pid("issn:0302-8933")]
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


def empty_ror_page() -> dict:
    return {
        "items": [],
        "number_of_results": 0,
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
        return await _fetch_openalex(client, [pid("issn:1476-4687")])


async def test_openalex_root_without_ror_resolves_through_ror(httpx_mock) -> None:
    root = {
        "id": "https://openalex.org/P4310319965",
        "display_name": "Springer Nature",
        "ids": {
            "openalex": "https://openalex.org/P4310319965",
            "wikidata": "https://www.wikidata.org/entity/Q180419",
        },
        "lineage": ["https://openalex.org/P4310319965"],
    }
    fetched = await fetch_nature_with_root(httpx_mock, root, ror_page("0117jxy09"))
    pair = fetched.found[pid("issn:1476-4687")][0]
    assert pair.host is not None
    assert pair.host.name == "Springer Nature"
    assert pair.host.ror == "0117jxy09"


async def test_openalex_ror_falls_back_to_the_grid_id(httpx_mock) -> None:
    root = {
        "id": "https://openalex.org/P4310319965",
        "display_name": "Springer Nature",
        "ids": {
            "openalex": "https://openalex.org/P4310319965",
            "wikidata": "Q99999999",
            "grid": "grid.419560.e",
        },
        "lineage": ["https://openalex.org/P4310319965"],
    }
    fetched = await fetch_nature_with_root(
        httpx_mock,
        root,
        empty_ror_page(),
        ror_page("0117jxy09", [{"type": "grid", "all": ["grid.419560.e"]}]),
    )
    pair = fetched.found[pid("issn:1476-4687")][0]
    assert pair.host is not None and pair.host.ror == "0117jxy09"


async def test_openalex_ror_rejects_an_ambiguous_match(httpx_mock) -> None:
    root = {
        "id": "https://openalex.org/P4310319965",
        "display_name": "Springer Nature",
        "ids": {
            "openalex": "https://openalex.org/P4310319965",
            "wikidata": "Q99999999",
        },
        "lineage": ["https://openalex.org/P4310319965"],
    }
    page = ror_page("0117jxy09")
    page["items"].append(dict(page["items"][0], id="https://ror.org/02s2vbk84"))
    page["number_of_results"] = 2
    fetched = await fetch_nature_with_root(httpx_mock, root, page)
    pair = fetched.found[pid("issn:1476-4687")][0]
    assert pair.host is not None and pair.host.ror is None
