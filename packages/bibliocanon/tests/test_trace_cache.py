"""Trace and cache tests: asks, on_ask, store reuse, harvest storage,
rule explanations, join evidence, and store administration."""

import hashlib
import json
import re
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from bibliofabric import BaseApiClient
from bibliofabric.crossref.models import Work as CrossrefWork
from bibliofabric.datacite import DataCiteDoi
from bibliofabric.openalex.models import Work as OpenAlexWork
from pytest_httpx import HTTPXMock

from bibliocanon import (
    Ask,
    Canon,
    EntityKind,
    Pid,
    ResponseMeta,
    RuleInfo,
    Store,
    Strategy,
    explain,
    explain_all,
    join_evidence,
)
from bibliocanon.adapters.work.crossref import to_record as crossref_to_record
from bibliocanon.adapters.work.datacite import to_record as datacite_to_record
from bibliocanon.adapters.work.openalex import to_record as openalex_to_record
from bibliocanon.harvest import OaiSettings, harvest
from bibliocanon.resolver import Resolver, SourceFailure
from bibliocanon.sources import SOURCES as ALL_SOURCES
from bibliocanon.sources.work import _fetch_crossref

FIXTURES = Path(__file__).parent / "fixtures" / "work"
OAI_FIXTURES = FIXTURES / "oai"
CROSSREF = re.compile(r"https://api\.crossref\.org/.*")
DOI = "10.1002/adma.201806590"
ENDPOINT = "https://example.org/oai"
SOURCES = {EntityKind.WORK: ["crossref"]}


def _fixture(path: str) -> dict:
    return json.loads((FIXTURES / path).read_text())


FETCHED = datetime(2026, 12, 11, tzinfo=UTC)


def _work_record(name: str):
    """Parse a real fixture payload with the real adapter; no shortcuts."""
    path = FIXTURES / name
    payload = json.loads(path.read_text())
    if name.startswith("crossref/"):
        model = CrossrefWork.model_validate(payload.get("message", payload))
        return crossref_to_record(model, fetched_at=FETCHED)
    if name.startswith("openalex/"):
        model = OpenAlexWork.model_validate(payload)
        return openalex_to_record(model, fetched_at=FETCHED)
    model = DataCiteDoi.model_validate(payload["data"])
    return datacite_to_record(model, fetched_at=FETCHED)


async def test_cache_reuse_skips_http_and_emits_cached_asks(
    httpx_mock: HTTPXMock,
) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://doi\.org/ra/.*"), json=[], is_reusable=True
    )
    httpx_mock.add_response(
        url=CROSSREF,
        json=_fixture("crossref/adma-funders-jats-abstract.json"),
        is_reusable=True,
    )
    first: list[Ask] = []
    with Store() as store:
        canon = Canon(store=store, sources=SOURCES, on_ask=first.append)
        [result] = await canon.works([f"doi:{DOI}"])
        assert result.entity is not None
        assert first and not first[0].cached
        assert store.stats()["asks"] == 1

        second: list[Ask] = []
        httpx_mock.reset()
        canon2 = Canon(
            store=store,
            sources=SOURCES,
            on_ask=second.append,
            max_age=timedelta(hours=1),
        )
        [reused] = await canon2.works([f"doi:{DOI}"])
        assert reused.entity is not None
        assert second and all(ask.cached for ask in second)
        assert second[0].found
        assert not second[0].failures
        assert not [
            request
            for request in httpx_mock.get_requests()
            if "crossref" in str(request.url)
        ]


async def test_failed_ask_is_not_reused(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://doi\.org/ra/.*"), json=[], is_reusable=True
    )
    with Store() as store:
        httpx_mock.add_response(url=CROSSREF, status_code=500, text="boom")
        canon = Canon(store=store, sources=SOURCES, rounds=1)
        [result] = await canon.works([f"doi:{DOI}"])
        assert result.entity is None
        assert result.failures
        stored = store.latest_ask("crossref", "doi", DOI, entity="work")
        assert stored is not None and stored.outcome == "failed"
        [failure] = stored.failures
        assert failure.source == "crossref" and failure.retryable

        httpx_mock.reset()
        httpx_mock.add_response(
            url=re.compile(r"https://doi\.org/ra/.*"), json=[], is_reusable=True
        )
        httpx_mock.add_response(
            url=CROSSREF, json=_fixture("crossref/adma-funders-jats-abstract.json")
        )
        canon2 = Canon(store=store, sources=SOURCES, max_age=timedelta(hours=1))
        [retried] = await canon2.works([f"doi:{DOI}"])
        assert retried.entity is not None
        assert httpx_mock.get_requests()


async def _crossref_with_note(client, pids, timeout):
    """The real Crossref fetch, plus one non-fatal note per identifier."""
    fetched = await _fetch_crossref(client, pids, timeout)
    for pid in pids:
        fetched.warnings[pid] = [RuntimeError("Index citations lookup failed")]
    return fetched


def _ask_with_note(monkeypatch: pytest.MonkeyPatch) -> None:
    spec = ALL_SOURCES[EntityKind.WORK]["crossref"]
    monkeypatch.setitem(
        ALL_SOURCES[EntityKind.WORK],
        "crossref",
        replace(spec, fetch=_crossref_with_note),
    )


async def test_warning_note_is_persisted(
    httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://doi\.org/ra/.*"), json=[], is_reusable=True
    )
    httpx_mock.add_response(
        url=CROSSREF,
        json=_fixture("crossref/adma-funders-jats-abstract.json"),
        is_reusable=True,
    )
    _ask_with_note(monkeypatch)
    with Store() as store:
        canon = Canon(store=store, sources=SOURCES, rounds=1)
        [result] = await canon.works([f"doi:{DOI}"])
        assert result.entity is not None
        stored = store.latest_ask("crossref", "doi", DOI, entity="work")
        assert stored is not None and stored.outcome == "found"
        [failure] = stored.failures
        assert (failure.source, failure.error_type) == ("crossref", "RuntimeError")
        assert failure.message == "Index citations lookup failed"
        assert not failure.retryable


async def test_cached_ask_replays_stored_failures(
    httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://doi\.org/ra/.*"), json=[], is_reusable=True
    )
    httpx_mock.add_response(
        url=CROSSREF,
        json=_fixture("crossref/adma-funders-jats-abstract.json"),
        is_reusable=True,
    )
    _ask_with_note(monkeypatch)
    with Store() as store:
        canon = Canon(store=store, sources=SOURCES, rounds=1)
        await canon.works([f"doi:{DOI}"])

        httpx_mock.reset()
        canon2 = Canon(
            store=store, sources=SOURCES, rounds=1, max_age=timedelta(hours=1)
        )
        [reused] = await canon2.works([f"doi:{DOI}"])
        assert reused.entity is not None
        assert reused.failures
        assert reused.failures[0].message == "Index citations lookup failed"
        [cached_ask] = reused.asks
        assert cached_ask.cached
        assert cached_ask.failures == reused.failures
        assert not [
            request
            for request in httpx_mock.get_requests()
            if "crossref" in str(request.url)
        ]


async def _crossref_through_a_pmcid(client, pids, timeout):
    """The real Crossref fetch, with every DOI recorded as reached through a PMCID."""
    fetched = await _fetch_crossref(client, pids, timeout)
    for pid in pids:
        fetched.routed[pid] = Pid(scheme="pmcid", value="PMC6549058")
    return fetched


async def test_routed_identifier_is_traced_stored_and_replayed(
    httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://doi\.org/ra/.*"), json=[], is_reusable=True
    )
    httpx_mock.add_response(
        url=CROSSREF,
        json=_fixture("crossref/adma-funders-jats-abstract.json"),
        is_reusable=True,
    )
    spec = ALL_SOURCES[EntityKind.WORK]["crossref"]
    monkeypatch.setitem(
        ALL_SOURCES[EntityKind.WORK],
        "crossref",
        replace(spec, fetch=_crossref_through_a_pmcid),
    )
    traced = {f"doi:{DOI}": "pmcid:PMC6549058"}
    asks: list[Ask] = []
    with Store() as store:
        canon = Canon(store=store, sources=SOURCES, rounds=1, on_ask=asks.append)
        await canon.works([f"doi:{DOI}"])
        [ask] = asks
        assert ask.identifier_used == traced
        stored = store.latest_ask("crossref", "doi", DOI, entity="work")
        assert stored is not None and stored.identifier_used == traced

        httpx_mock.reset()
        canon2 = Canon(
            store=store, sources=SOURCES, rounds=1, max_age=timedelta(hours=1)
        )
        [reused] = await canon2.works([f"doi:{DOI}"])
        [cached_ask] = reused.asks
        assert cached_ask.cached
        assert cached_ask.identifier_used == traced
        assert not [
            request
            for request in httpx_mock.get_requests()
            if "crossref" in str(request.url)
        ]


def test_response_digest_and_old_rows(tmp_path: Path) -> None:
    body = b'{"answer": 1}'
    with Store() as store:
        rid = store.add_response(
            "crossref",
            httpx.Response(
                200, content=body, request=httpx.Request("GET", "https://x.test/1")
            ),
        )
        assert store.response_meta(rid).sha256 == hashlib.sha256(body).hexdigest()

    # A store made before the digest column keeps NULL on its old rows.
    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE responses ("
            " id INTEGER PRIMARY KEY,"
            " source TEXT NOT NULL,"
            " method TEXT NOT NULL,"
            " url TEXT NOT NULL,"
            " status INTEGER NOT NULL,"
            " content_type TEXT,"
            " body BLOB NOT NULL,"
            " size INTEGER NOT NULL DEFAULT 0,"
            " compressed INTEGER NOT NULL DEFAULT 0,"
            " fetched_at TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO responses (source, method, url, status, body, size, fetched_at)"
            " VALUES ('crossref', 'GET', 'https://x.test/1', 200, ?, ?, ?)",
            (body, len(body), datetime(2026, 1, 1, tzinfo=UTC).isoformat()),
        )
    with Store(path) as store:
        assert store.response_meta(1).sha256 is None


def test_store_created_before_failures_keeps_working(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE asks ("
            " id INTEGER PRIMARY KEY,"
            " source TEXT NOT NULL,"
            " entity TEXT NOT NULL,"
            " scheme TEXT NOT NULL,"
            " value TEXT NOT NULL,"
            " outcome TEXT NOT NULL"
            " CHECK (outcome IN ('found', 'not_found', 'failed')),"
            " record_keys TEXT NOT NULL,"
            " response_ids TEXT NOT NULL,"
            " asked_at TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO asks (source, entity, scheme, value, outcome, record_keys,"
            " response_ids, asked_at) VALUES"
            " ('crossref', 'work', 'doi', ?, 'not_found', '[]', '[]', ?)",
            (DOI, datetime(2026, 1, 1, tzinfo=UTC).isoformat()),
        )
    with Store(path) as store:
        stored = store.latest_ask("crossref", "doi", DOI, entity="work")
        assert stored is not None and stored.outcome == "not_found"
        assert stored.failures == []
        assert stored.identifier_used == {}


async def test_on_ask_receives_every_ask(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://doi\.org/ra/.*"), json=[], is_reusable=True
    )
    httpx_mock.add_response(
        url=CROSSREF,
        json=_fixture("crossref/adma-funders-jats-abstract.json"),
        is_reusable=True,
    )
    asks: list[Ask] = []
    canon = Canon(sources=SOURCES, on_ask=asks.append)
    await canon.works([f"doi:{DOI}"])
    assert len(asks) == 1
    ask = asks[0]
    assert ask.round == 1
    assert ask.source == "crossref"
    assert Pid.of("doi", DOI) in ask.pids
    assert ask.started_at.tzinfo is UTC
    assert ask.duration_ms >= 0
    assert ask.response_ids == []
    assert not ask.cached


async def test_resolution_asks_are_filtered(httpx_mock: HTTPXMock) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://doi\.org/ra/.*"), json=[], is_reusable=True
    )
    httpx_mock.add_response(
        url=CROSSREF,
        json=_fixture("crossref/adma-funders-jats-abstract.json"),
        is_reusable=True,
    )
    canon = Canon(sources=SOURCES, rounds=1)
    results = await canon.works([f"doi:{DOI}", "doi:10.1234/unknown"])
    assert len(results) == 2
    for result in results:
        assert result.asks
        asked = {result.query, *(result.entity.identifiers if result.entity else ())}
        for ask in result.asks:
            assert set(ask.pids) & asked


async def test_harvest_stores_responses_and_response_ids(httpx_mock: HTTPXMock) -> None:
    identify = (OAI_FIXTURES / "hal-identify.xml").read_text()
    page = (OAI_FIXTURES / "hal-record.xml").read_text()
    httpx_mock.add_response(url=re.compile(rf"{ENDPOINT}.*"), text=identify)
    httpx_mock.add_response(url=re.compile(rf"{ENDPOINT}.*"), text=page)
    with Store() as store:
        canon = Canon(store=store)
        entities = await canon.harvest(ENDPOINT, enrich=False)
        assert any(entity.KIND is EntityKind.WORK for entity in entities)
        records = store.records(EntityKind.WORK)
        assert records
        assert all(record.response_id is not None for record in records)
        assert records[0].response_id is not None
        meta = store.response_meta(records[0].response_id)
        assert isinstance(meta, ResponseMeta)
        assert meta.source == "oai"
        assert meta.status == 200
        assert meta.size == len(page.encode())
        assert store.response_body(meta.id) == page.encode()
        assert store.stats()["responses"] == 2


async def test_harvest_multipage_resumption_token_response_ids(
    httpx_mock: HTTPXMock,
) -> None:
    identify = (OAI_FIXTURES / "hal-identify.xml").read_text()
    page1 = (
        "<OAI-PMH xmlns='http://www.openarchives.org/OAI/2.0/' "
        "xmlns:oai_dc='http://www.openarchives.org/OAI/2.0/oai_dc/' "
        "xmlns:dc='http://purl.org/dc/elements/1.1/'>"
        "<responseDate>2026-12-19T00:00:00Z</responseDate>"
        "<request verb='ListRecords'>https://example.org/oai</request>"
        "<ListRecords>"
        "<record><header><identifier>oai:test:1</identifier>"
        "<datestamp>2024-01-01</datestamp></header>"
        "<metadata><oai_dc:dc><dc:title>Page One Work</dc:title></oai_dc:dc></metadata>"
        "</record>"
        "<resumptionToken>tok-page-2</resumptionToken>"
        "</ListRecords></OAI-PMH>"
    )
    page2 = (
        "<OAI-PMH xmlns='http://www.openarchives.org/OAI/2.0/' "
        "xmlns:oai_dc='http://www.openarchives.org/OAI/2.0/oai_dc/' "
        "xmlns:dc='http://purl.org/dc/elements/1.1/'>"
        "<responseDate>2026-12-19T00:00:01Z</responseDate>"
        "<request verb='ListRecords'>https://example.org/oai</request>"
        "<ListRecords>"
        "<record><header><identifier>oai:test:2</identifier>"
        "<datestamp>2024-01-02</datestamp></header>"
        "<metadata><oai_dc:dc><dc:title>Page Two Work</dc:title></oai_dc:dc></metadata>"
        "</record>"
        "<resumptionToken/>"
        "</ListRecords></OAI-PMH>"
    )
    httpx_mock.add_response(
        url=re.compile(rf"{ENDPOINT}\?verb=Identify$"), text=identify
    )
    httpx_mock.add_response(
        url=re.compile(rf"{ENDPOINT}\?verb=ListRecords&metadataPrefix=oai_dc$"),
        text=page1,
    )
    httpx_mock.add_response(
        url=re.compile(rf"{ENDPOINT}\?verb=ListRecords&resumptionToken=tok-page-2$"),
        text=page2,
    )
    with Store() as store:
        records = await harvest(ENDPOINT, store=store)
        assert store.stats()["responses"] == 3
        venue = next(r for r in records if r.kind is EntityKind.VENUE)
        works = {r.record_id: r for r in records if r.kind is EntityKind.WORK}
        assert set(works) == {"oai:test:1", "oai:test:2"}
        assert venue.response_id is not None
        assert works["oai:test:1"].response_id is not None
        assert works["oai:test:2"].response_id is not None
        assert venue.response_id != works["oai:test:1"].response_id
        assert works["oai:test:1"].response_id != works["oai:test:2"].response_id
        assert store.response_body(venue.response_id) == identify.encode()
        assert store.response_body(works["oai:test:1"].response_id) == page1.encode()
        assert store.response_body(works["oai:test:2"].response_id) == page2.encode()


async def test_adapter_failure_is_never_cached_as_not_found(
    httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    httpx_mock.add_response(
        url=re.compile(r"https://doi\.org/ra/.*"), json=[], is_reusable=True
    )
    httpx_mock.add_response(
        url=CROSSREF,
        json=_fixture("crossref/adma-funders-jats-abstract.json"),
        is_reusable=True,
    )

    def broken(spec, model, fetched_at, response_id):
        return SourceFailure.of(spec.name, RuntimeError("boom"))

    monkeypatch.setattr(Resolver, "_adapt", staticmethod(broken))
    with Store() as store:
        canon = Canon(store=store, sources=SOURCES, rounds=1)
        [result] = await canon.works([f"doi:{DOI}"])
        assert result.entity is None
        assert result.failures
        stored = store.latest_ask("crossref", "doi", DOI, entity="work")
        assert stored is not None and stored.outcome == "failed"

        # A failed ask is never reused, so the cached call asks again.
        cached = Canon(
            store=store, sources=SOURCES, rounds=1, max_age=timedelta(hours=1)
        )
        [retried] = await cached.works([f"doi:{DOI}"])
        crossref_calls = [
            request
            for request in httpx_mock.get_requests()
            if "api.crossref.org" in str(request.url)
        ]
        assert len(crossref_calls) == 2
        assert retried.entity is None


async def test_two_pids_of_one_record_stay_found(httpx_mock: HTTPXMock) -> None:
    work = {
        "id": "https://openalex.org/W2100837269",
        "doi": "https://doi.org/10.1002/adma.201806590",
        "title": "A title",
        "publication_year": 2019,
        "type": "article",
        "ids": {
            "openalex": "https://openalex.org/W2100837269",
            "doi": "https://doi.org/10.1002/adma.201806590",
            "pmid": "https://pubmed.ncbi.nlm.nih.gov/12345678/",
        },
    }
    httpx_mock.add_response(
        url=re.compile(r"https://api\.openalex\.org/works\?.*"),
        json={"results": [work]},
        is_reusable=True,
    )
    with Store() as store:
        canon = Canon(store=store, sources={EntityKind.WORK: ["openalex"]}, rounds=1)
        results = await canon.works(["doi:10.1002/adma.201806590", "pmid:12345678"])
        assert all(result.entity is not None for result in results)
        stored = store.latest_ask("openalex", "pmid", "12345678", entity="work")
        assert stored is not None and stored.outcome == "found"


async def test_harvest_deleted_records_do_not_count_against_limit(
    httpx_mock: HTTPXMock,
) -> None:
    identify = (OAI_FIXTURES / "hal-identify.xml").read_text()
    page = (OAI_FIXTURES / "hal-record.xml").read_text()
    deleted = (
        "<OAI-PMH xmlns='http://www.openarchives.org/OAI/2.0/'>"
        "<responseDate>2026-12-11T00:00:00Z</responseDate>"
        '<request verb="ListRecords">x</request>'
        "<ListRecords><record>"
        '<header status="deleted"><identifier>oai:hal:gone</identifier>'
        "<datestamp>2020-01-01</datestamp></header>"
        "</record><resumptionToken/>"
        "<record>" + page.split("<record>", 1)[1]
    )
    httpx_mock.add_response(url=re.compile(rf"{ENDPOINT}.*"), text=identify)
    httpx_mock.add_response(url=re.compile(rf"{ENDPOINT}.*"), text=deleted)
    with Store() as store:
        canon = Canon(store=store)
        entities = await canon.harvest(ENDPOINT, limit=1, enrich=False)
        works = [entity for entity in entities if entity.KIND is EntityKind.WORK]
        assert len(works) == 1


def _oai_client() -> BaseApiClient:
    """The harvest client a factory would build, without network settings."""
    return BaseApiClient(
        base_url=ENDPOINT,
        settings=OaiSettings(
            _env_file=None, follow_redirects=True, max_requests_per_second=10.0
        ),
    )


async def test_harvest_takes_the_oai_client_from_clients(httpx_mock: HTTPXMock) -> None:
    identify = (OAI_FIXTURES / "hal-identify.xml").read_text()
    page = (OAI_FIXTURES / "hal-record.xml").read_text()
    httpx_mock.add_response(url=re.compile(rf"{ENDPOINT}.*"), text=identify)
    httpx_mock.add_response(url=re.compile(rf"{ENDPOINT}.*"), text=page)
    built: list[bool] = []

    def factory() -> BaseApiClient:
        built.append(True)
        return _oai_client()

    with Store() as store:
        canon = Canon(store=store, clients={"oai": factory})
        entities = await canon.harvest(ENDPOINT, enrich=False)
    assert built, "the factory built the harvest client"
    assert any(entity.KIND is EntityKind.WORK for entity in entities)


async def test_harvest_uses_a_ready_client_and_leaves_it_open(
    httpx_mock: HTTPXMock,
) -> None:
    identify = (OAI_FIXTURES / "hal-identify.xml").read_text()
    page = (OAI_FIXTURES / "hal-record.xml").read_text()
    httpx_mock.add_response(url=re.compile(rf"{ENDPOINT}.*"), text=identify)
    httpx_mock.add_response(url=re.compile(rf"{ENDPOINT}.*"), text=page)
    client = _oai_client()
    with Store() as store:
        records = await harvest(ENDPOINT, client=client, store=store)
        assert records
        assert records[0].kind is EntityKind.VENUE
        assert any(record.kind is EntityKind.WORK for record in records)
        # The harvest's store listener leaves with it, so a reused client
        # does not store every later response again (BC-1).
        assert client._response_listeners == []
        # A ready client stays open: it answers a second harvest.
        httpx_mock.add_response(url=re.compile(rf"{ENDPOINT}.*"), text=identify)
        httpx_mock.add_response(url=re.compile(rf"{ENDPOINT}.*"), text=page)
        records = await harvest(ENDPOINT, client=client, store=store)
        assert records
    await client.aclose()


def test_explain_sentences() -> None:
    title = explain(EntityKind.WORK, "title")
    assert isinstance(title, RuleInfo)
    assert title.strategy is Strategy.AUTHORITY
    assert title.comparator == "compare_text"
    assert title.comparator_doc is not None
    assert title.comparator_doc.startswith("Titles and other texts")
    assert "crossref" in title.order
    assert title.description.startswith(
        "Takes the value of the first source in the order"
    )

    follows = explain(EntityKind.WORK, "source_type")
    assert follows.follows == "type"
    assert follows.description == (
        "Takes the value of the source_type field of the record that won "
        "the type field."
    )

    keywords = explain(EntityKind.WORK, "keywords")
    assert keywords.strategy is Strategy.UNION
    assert keywords.description.startswith("Merges the items of every source")

    retracted = explain(EntityKind.WORK, "retracted")
    assert retracted.strategy is Strategy.ANY_TRUE
    assert retracted.description == (
        "Reports true when at least one source reports the field as true."
    )

    fields = [info.field for info in explain_all(EntityKind.WORK)]
    assert {"title", "keywords", "retracted"} <= set(fields)
    assert fields.index("title") < fields.index("source_type")

    with pytest.raises(ValueError, match="no fusion rule"):
        explain(EntityKind.WORK, "not_a_field")


def test_join_evidence_lists_shared_identifiers() -> None:
    # The Crossref and OpenAlex records of PeerJ 4375 share the article DOI;
    # two copies of the same DataCite record share all of their identifiers.
    datacite = _work_record("datacite/zenodo-funding-cc-by-nc.json")
    edges = join_evidence(
        [
            _work_record("crossref/peerj.4375.json"),
            _work_record("openalex/peerj.4375.json"),
            datacite,
            datacite,
        ]
    )
    assert {edge.pid.scheme for edge in edges} == {"doi"}
    crossref_openalex = [
        edge
        for edge in edges
        if edge.left.startswith("crossref:") and edge.right.startswith("openalex:")
    ]
    assert len(crossref_openalex) == 1
    assert crossref_openalex[0].pid.scheme == "doi"
    # The DataCite copy pair shares its three DOI links; its arXiv links
    # carry a related, not a same, kind and do not join.
    # Two copies of one record share a single record key, so they add no
    # edges, and the DataCite DOIs match nothing else in the list.
    assert len(edges) == 1


def test_join_evidence_without_shared_identifiers() -> None:
    assert (
        join_evidence(
            [
                _work_record("crossref/peerj.4375.json"),
                _work_record("datacite/4tu-dataset-handle.json"),
            ]
        )
        == []
    )


def test_store_forget_and_stats() -> None:
    record = _work_record("datacite/4tu-dataset-handle.json")
    doi = record.links[0].pid
    with Store() as store:
        response_id = store.add_response(
            "datacite",
            httpx.Response(
                200,
                content=b"{}",
                headers={"content-type": "application/json"},
                request=httpx.Request("GET", "https://api.crossref.org/works/x"),
            ),
        )
        store.add_records([record])
        store.add_ask(
            source="datacite",
            entity=str(EntityKind.WORK),
            scheme=doi.scheme,
            value=doi.value,
            outcome="found",
            record_keys=[("datacite", "work", record.record_id)],
            response_ids=[response_id],
            asked_at=datetime(2026, 12, 10, tzinfo=UTC),
        )
        stats = store.stats()
        assert stats["responses"] == 1
        assert stats["records"] == 1
        assert stats["asks"] == 1
        sources = stats["sources"]
        assert isinstance(sources, dict)
        assert sources == {"datacite": {"responses": 1, "records": 1, "asks": 1}}

        removed = store.forget(
            source="datacite", older_than=datetime(2026, 12, 11, tzinfo=UTC)
        )
        assert removed == 1
        assert store.stats()["asks"] == 0
        assert store.stats()["records"] == 1

        assert store.forget(source="nobody") == 0
        assert store.forget(source="datacite") == 4
        assert store.stats() == {
            "responses": 0,
            "records": 0,
            "links": 0,
            "asks": 0,
            "sources": {},
        }
        with pytest.raises(ValueError, match="no stored response"):
            store.response_meta(response_id)


def test_store_forget_keeps_recent_rows() -> None:
    with Store() as store:
        store.add_records([_work_record("datacite/4tu-dataset-handle.json")])
        assert store.forget(older_than=datetime(2026, 12, 11, tzinfo=UTC)) == 0
        assert store.stats()["records"] == 1
        assert store.forget(kind=EntityKind.PERSON) == 0
        assert store.forget(kind=EntityKind.WORK) == 3


async def test_cached_batch_resolve_avoids_n_plus_one_queries(make_record) -> None:
    sources = ["crossref", "datacite", "openalex", "openaire", "europepmc"]
    pids = [Pid(scheme="doi", value=f"10.1234/cache.{i:03d}") for i in range(50)]
    now = datetime.now(UTC)

    with Store() as store:
        with store.transaction():
            records = []
            for source in sources:
                for i, pid in enumerate(pids):
                    record_id = f"{source}-{i:03d}"
                    records.append(
                        make_record(
                            source,
                            record_id,
                            same=[f"doi:{pid.value}"],
                            title=f"Cached Work {i}",
                        )
                    )
                    store.add_ask(
                        source=source,
                        entity=str(EntityKind.WORK),
                        scheme=pid.scheme,
                        value=pid.value,
                        outcome="found",
                        record_keys=[(source, str(EntityKind.WORK), record_id)],
                        response_ids=[],
                        asked_at=now,
                        commit=False,
                    )
            store.add_records(records, commit=False)

        select_count = 0

        def count_selects(sql: str) -> None:
            nonlocal select_count
            if sql.lstrip().upper().startswith("SELECT"):
                select_count += 1

        asks: list[Ask] = []
        resolver = Resolver(
            EntityKind.WORK,
            sources=sources,
            store=store,
            rounds=1,
            max_age=timedelta(hours=168),
            on_ask=asks.append,
        )
        store._db.set_trace_callback(count_selects)
        try:
            results = await resolver.resolve(pids)
        finally:
            store._db.set_trace_callback(None)

        assert len(results) == 50
        assert all(result.entity is not None for result in results)
        assert all(set(result.sources_answered) == set(sources) for result in results)
        assert len(asks) == len(sources)
        assert all(ask.cached and ask.pids == pids for ask in asks)
        assert select_count <= 20
