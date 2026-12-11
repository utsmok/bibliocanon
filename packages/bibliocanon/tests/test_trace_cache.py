"""Trace and cache tests: asks, on_ask, store reuse, harvest storage,
rule explanations, join evidence, and store administration."""

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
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
from bibliocanon.model import Link, LinkKind
from bibliocanon.record import SourceRecord
from bibliocanon.resolver import Resolver, SourceFailure
from bibliocanon.work import WorkFacts

FIXTURES = Path(__file__).parent / "fixtures" / "work"
OAI_FIXTURES = FIXTURES / "oai"
CROSSREF = re.compile(r"https://api\.crossref\.org/.*")
DOI = "10.1002/adma.201806590"
ENDPOINT = "https://example.org/oai"
SOURCES = {EntityKind.WORK: ["crossref"]}


def _fixture(path: str) -> dict:
    return json.loads((FIXTURES / path).read_text())


def _record(
    source: str, record_id: str, same: list[Pid], response_id: int | None = None
) -> SourceRecord:
    return SourceRecord(
        source=source,
        record_id=record_id,
        fetched_at=datetime(2026, 12, 11, tzinfo=UTC),
        facts=WorkFacts(title="A title"),
        links=[Link(kind=LinkKind.SAME, pid=pid) for pid in same],
        response_id=response_id,
    )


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
    doi = Pid.of("doi", DOI)
    arxiv = Pid.of("arxiv", "2401.12345")
    assert doi is not None and arxiv is not None
    edges = join_evidence(
        [
            _record("crossref", "one", [doi]),
            _record("openalex", "two", [doi, arxiv]),
            _record("datacite", "three", [arxiv]),
            _record("datacite", "three", [arxiv]),
        ]
    )
    assert {(edge.left, edge.right, edge.pid.scheme) for edge in edges} == {
        ("crossref:one", "openalex:two", "doi"),
        ("datacite:three", "openalex:two", "arxiv"),
    }


def test_join_evidence_without_shared_identifiers() -> None:
    doi = Pid.of("doi", DOI)
    assert doi is not None
    assert join_evidence([_record("crossref", "one", [doi])]) == []


def test_store_forget_and_stats() -> None:
    doi = Pid.of("doi", DOI)
    assert doi is not None
    with Store() as store:
        response_id = store.add_response(
            "crossref",
            httpx.Response(
                200,
                content=b"{}",
                headers={"content-type": "application/json"},
                request=httpx.Request("GET", "https://api.crossref.org/works/x"),
            ),
        )
        store.add_records([_record("crossref", "one", [doi], response_id)])
        store.add_ask(
            source="crossref",
            entity=str(EntityKind.WORK),
            scheme=doi.scheme,
            value=doi.value,
            outcome="found",
            record_keys=[("crossref", "work", "one")],
            response_ids=[response_id],
            asked_at=datetime(2026, 12, 10, tzinfo=UTC),
        )
        stats = store.stats()
        assert stats["responses"] == 1
        assert stats["records"] == 1
        assert stats["asks"] == 1
        sources = stats["sources"]
        assert isinstance(sources, dict)
        assert sources == {"crossref": {"responses": 1, "records": 1, "asks": 1}}

        removed = store.forget(
            source="crossref", older_than=datetime(2026, 12, 11, tzinfo=UTC)
        )
        assert removed == 1
        assert store.stats()["asks"] == 0
        assert store.stats()["records"] == 1

        assert store.forget(source="nobody") == 0
        assert store.forget(source="crossref") == 3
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
    doi = Pid.of("doi", DOI)
    assert doi is not None
    with Store() as store:
        store.add_records([_record("crossref", "one", [doi])])
        assert store.forget(older_than=datetime(2026, 12, 11, tzinfo=UTC)) == 0
        assert store.stats()["records"] == 1
        assert store.forget(kind=EntityKind.PERSON) == 0
        assert store.forget(kind=EntityKind.WORK) == 2
