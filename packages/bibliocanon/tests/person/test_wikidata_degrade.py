"""Tests for GND validation and Wikidata chunking/escaping/degradation (BC-6)."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from bibliofabric.wikidata import WikidataClient, WikidataSettings

from bibliocanon.model import Pid
from bibliocanon.sources.person import _WIKIDATA_CHUNK, _fetch_wikidata


@pytest.mark.parametrize(
    "raw",
    [
        "118540258",
        "1194705014",
        "102030405X",
        "4003233-9",
        "7999999-0",
        "1-0",
        "30012345X",
    ],
)
def test_gnd_shape_accepts_valid_values(raw: str) -> None:
    pid = Pid.of("gnd", raw)
    assert pid is not None
    assert pid.scheme == "gnd"


@pytest.mark.parametrize(
    "raw",
    [
        '123" } UNION { ?s ?p ?o } #',
        "not-a-gnd",
        "12345",
        "123456789012",
        "Q12345",
    ],
)
def test_gnd_shape_rejects_malformed_values(raw: str) -> None:
    assert Pid.of("gnd", raw) is None


def _wikidata_client(handler) -> WikidataClient:
    settings = WikidataSettings(
        _env_file=None,
        max_requests_per_second=1_000_000.0,
        max_concurrency=8,
        max_retries=0,
        timeout=5.0,
    )
    client = WikidataClient(settings=settings)
    transport = httpx.MockTransport(handler)
    client._http_client = httpx.AsyncClient(
        transport=transport,
        base_url=str(client._http_client.base_url),
    )
    client._query_client._http_client = httpx.AsyncClient(
        transport=transport,
        base_url=str(client._query_client._http_client.base_url),
    )
    return client


def _sparql_query(request: httpx.Request) -> str:
    params = parse_qs(urlparse(str(request.url)).query)
    if "query" in params:
        return params["query"][0]
    return request.content.decode()


def _person_binding(key: str, qid: str) -> dict:
    return {
        "head": {"vars": ["key", "item", "itemLabel"]},
        "results": {
            "bindings": [
                {
                    "key": {"type": "literal", "value": key},
                    "item": {
                        "type": "uri",
                        "value": f"http://www.wikidata.org/entity/{qid}",
                    },
                    "itemLabel": {"type": "literal", "value": "Ada Lovelace"},
                }
            ]
        },
    }


async def test_fetch_wikidata_escapes_literals_and_validates_qids() -> None:
    seen_queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        query = _sparql_query(request)
        seen_queries.append(query)
        if "Q42" in query:
            return httpx.Response(
                200,
                json=_person_binding("http://www.wikidata.org/entity/Q42", "Q42"),
            )
        return httpx.Response(
            200, json={"head": {"vars": []}, "results": {"bindings": []}}
        )

    bad_qid = Pid(scheme="wikidata", value="Q42 } UNION { ?s ?p ?o")
    good_qid = Pid(scheme="wikidata", value="Q42")
    tricky_viaf = Pid(scheme="viaf", value='123\\"456')

    client = _wikidata_client(handler)
    try:
        fetched = await _fetch_wikidata(client, [bad_qid, good_qid, tricky_viaf], 5.0)
    finally:
        await client.aclose()

    assert bad_qid in fetched.errors
    assert isinstance(fetched.errors[bad_qid], ValueError)
    assert good_qid in fetched.found
    assert any('\\"456' in q and "\\\\" in q for q in seen_queries)
    assert all("UNION" not in q for q in seen_queries)


async def test_fetch_wikidata_chunks_and_isolates_errors() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        query = _sparql_query(request)
        calls.append(query)
        if "wdt:P496 ?key" in query:
            # Fail the ORCID scheme completely.
            return httpx.Response(500, text="boom")
        # Return empty valid JSON for VIAF chunks.
        return httpx.Response(
            200,
            json={"head": {"vars": []}, "results": {"bindings": []}},
        )

    orcid_pid = Pid(scheme="orcid", value="0000-0002-1825-0097")
    viaf_pids = [
        Pid(scheme="viaf", value=str(1000 + i)) for i in range(_WIKIDATA_CHUNK + 5)
    ]

    client = _wikidata_client(handler)
    try:
        fetched = await _fetch_wikidata(client, [orcid_pid, *viaf_pids], 5.0)
    finally:
        await client.aclose()

    assert orcid_pid in fetched.errors
    # All VIAF pids succeeded (no error recorded) across 2 chunks.
    assert not any(pid in fetched.errors for pid in viaf_pids)
    viaf_calls = [q for q in calls if "wdt:P214 ?key" in q]
    assert len(viaf_calls) == 2
