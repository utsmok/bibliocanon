"""Adapter tests for Wikidata SPARQL work rows (BC-64)."""

from __future__ import annotations

from datetime import UTC, datetime

from bibliofabric.sparql import SparqlBindingValue

from bibliocanon.adapters.work import wikidata
from bibliocanon.model import LinkKind
from bibliocanon.work import WorkFacts

FETCHED_AT = datetime(2026, 12, 19, tzinfo=UTC)


def _uri(value: str) -> SparqlBindingValue:
    return SparqlBindingValue(type="uri", value=value)


def _lit(value: str) -> SparqlBindingValue:
    return SparqlBindingValue(type="literal", value=value)


def test_wikidata_to_record_maps_all_bindings() -> None:
    row = {
        "item": _uri("http://www.wikidata.org/entity/Q123456"),
        "itemLabel": _lit("  Attention Is All You Need  "),
        "dois": _lit("10.1000/a 10.1000/b invalid-doi"),
        "pmids": _lit("12345678"),
        "pmcids": _lit("PMC7654321"),
        "arxivs": _lit("1706.03762"),
        "openalexs": _lit("W2626778328"),
    }

    record = wikidata.to_record(row, fetched_at=FETCHED_AT, response_id=9)

    assert record.source == "wikidata"
    assert record.record_id == "Q123456"
    assert record.response_id == 9
    assert record.fetched_at == FETCHED_AT

    same = {
        (link.pid.scheme, link.pid.value)
        for link in record.links
        if link.kind is LinkKind.SAME
    }
    assert same == {
        ("wikidata", "Q123456"),
        ("doi", "10.1000/a"),
        ("doi", "10.1000/b"),
        ("pmid", "12345678"),
        ("pmcid", "PMC7654321"),
        ("arxiv", "1706.03762"),
        ("openalex", "W2626778328"),
    }
    assert isinstance(record.facts, WorkFacts)
    assert record.facts.title == "Attention Is All You Need"


def test_wikidata_to_record_handles_missing_optional_bindings() -> None:
    row = {"item": _uri("http://www.wikidata.org/entity/Q42")}
    record = wikidata.to_record(row, fetched_at=FETCHED_AT)

    assert record.record_id == "Q42"
    assert [(link.pid.scheme, link.pid.value) for link in record.links] == [
        ("wikidata", "Q42")
    ]
    assert isinstance(record.facts, WorkFacts)
    assert record.facts.title is None


def test_wikidata_to_record_handles_missing_item() -> None:
    record = wikidata.to_record({}, fetched_at=FETCHED_AT)
    assert record.record_id == ""
    assert record.links == []


def test_wikidata_row_states_no_role() -> None:
    # The QID lookup reads no P31 statement, so the row carries no kind.
    row = {
        "item": _uri("http://www.wikidata.org/entity/Q123456"),
        "itemLabel": _lit("Attention Is All You Need"),
    }
    facts = wikidata.to_record(row, fetched_at=FETCHED_AT).facts
    assert isinstance(facts, WorkFacts)
    assert facts.article_kind is None
    assert facts.article_kind_approximate is None
