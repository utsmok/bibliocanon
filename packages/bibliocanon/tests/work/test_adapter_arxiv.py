"""Adapter tests for arXiv work entries (BC-64)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from bibliofabric.arxiv import ArxivEntry
from bibliofabric.arxiv.models import ArxivAuthor, ArxivLink

from bibliocanon.adapters.work import arxiv
from bibliocanon.article_kind import ArticleKind
from bibliocanon.model import LinkKind, PartialDate, Pid
from bibliocanon.work import LocationKind, WorkFacts, WorkType

FETCHED_AT = datetime(2026, 12, 19, tzinfo=UTC)


def test_arxiv_to_record_maps_full_entry() -> None:
    entry = ArxivEntry(
        id="http://arxiv.org/abs/2401.12345v2",
        title="  Quantum   Membranes\n  Revisited  ",
        summary="  An abstract\nwith whitespace. ",
        published=datetime(2024, 1, 15, 12, 0, tzinfo=UTC),
        authors=[
            ArxivAuthor(name="Ana Silva"),
            ArxivAuthor(name="Bo Chen"),
        ],
        links=[
            ArxivLink(
                href="https://arxiv.org/pdf/2401.12345v2",
                rel="related",
                type="application/pdf",
                title="pdf",
            )
        ],
        categories=["quant-ph", "cond-mat.mes-hall"],
        doi="10.1000/quantum.2024",
    )

    record = arxiv.to_record(entry, fetched_at=FETCHED_AT, response_id=42)

    assert record.source == "arxiv"
    assert record.record_id == "2401.12345"
    assert record.response_id == 42
    assert record.fetched_at == FETCHED_AT

    same_links = [
        (link.pid.scheme, link.pid.value)
        for link in record.links
        if link.kind is LinkKind.SAME
    ]
    assert ("arxiv", "2401.12345") in same_links
    assert ("doi", "10.1000/quantum.2024") in same_links

    facts = record.facts
    assert isinstance(facts, WorkFacts)
    assert facts.title == "Quantum Membranes Revisited"
    assert facts.abstract == "An abstract with whitespace."
    assert facts.type is WorkType.PREPRINT
    assert facts.issued == PartialDate(year=2024, month=1, day=15)
    assert facts.is_oa is True
    assert facts.keywords == ["quant-ph", "cond-mat.mes-hall"]
    assert facts.authors is not None
    assert [(a.given, a.family) for a in facts.authors] == [
        ("Ana", "Silva"),
        ("Bo", "Chen"),
    ]
    assert facts.locations is not None
    assert len(facts.locations) == 1
    assert facts.locations[0].url == "https://arxiv.org/pdf/2401.12345v2"
    assert facts.locations[0].pdf is True
    assert facts.locations[0].kind is LocationKind.PREPRINT


def test_arxiv_to_record_minimal_entry() -> None:
    entry = ArxivEntry(id="http://arxiv.org/abs/2305.00001")
    record = arxiv.to_record(entry, fetched_at=FETCHED_AT)

    assert record.record_id == "2305.00001"
    assert record.same_pids() == [Pid(scheme="arxiv", value="2305.00001")]
    assert isinstance(record.facts, WorkFacts)
    assert record.facts.title is None
    assert record.facts.authors is None
    assert record.facts.locations is None
    assert record.facts.issued is None
    assert record.facts.type is WorkType.PREPRINT
    assert record.facts.is_oa is True


def test_arxiv_to_record_requires_id() -> None:
    entry = ArxivEntry(id=None, title="No ID")
    with pytest.raises(ValueError, match="without an id"):
        arxiv.to_record(entry, fetched_at=FETCHED_AT)


def test_arxiv_preprint_only_implies_research() -> None:
    entry = ArxivEntry(id="http://arxiv.org/abs/2305.00001")
    facts = arxiv.to_record(entry, fetched_at=FETCHED_AT).facts
    assert isinstance(facts, WorkFacts)
    assert facts.article_kind is ArticleKind.RESEARCH
    assert facts.article_kind_approximate is True
