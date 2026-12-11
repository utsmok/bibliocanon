"""OpenCitations adapter tests against captured payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from bibliocanon.adapters.work.opencitations import SOURCE, TYPES, to_record
from bibliocanon.model import LinkKind
from bibliocanon.work import WorkType
from bibliofabric.opencitations.models import MetadataRecord

FIXTURES = Path(__file__).parent.parent / "fixtures" / "work" / "opencitations"
FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)


def record(name: str):
    row = MetadataRecord.model_validate(json.loads((FIXTURES / name).read_text()))
    return to_record(row, fetched_at=FETCHED_AT)


def test_source_and_types() -> None:
    assert SOURCE == "opencitations"
    assert TYPES["journal article"] is WorkType.ARTICLE
    assert TYPES["book chapter"] is WorkType.CHAPTER
    assert TYPES["dissertation"] is WorkType.DISSERTATION
    assert "something else" not in TYPES  # unknown labels fall back to OTHER


def test_perovskite_row() -> None:
    record_ = record("s41467-019-10468-7.json")
    assert record_.source == "opencitations"
    assert record_.record_id == "br/06501333097"
    by_pid = {str(link.pid): link.kind for link in record_.links}
    assert by_pid["doi:10.1038/s41467-019-10468-7"] is LinkKind.SAME
    assert by_pid["pmid:31189871"] is LinkKind.SAME
    assert by_pid["omid:br/06501333097"] is LinkKind.SAME
    assert by_pid["openalex:W3099070741"] is LinkKind.SAME
    facts = record_.facts
    assert facts.title == (
        "Absolute Energy Level Positions In Tin- And Lead-Based Halide Perovskites"
    )
    assert facts.type is WorkType.ARTICLE
    assert facts.source_type == "journal article"
    assert str(facts.issued) == "2019-06-12"
    assert facts.volume == "10"
    assert facts.issue == "1"
    assert facts.pages == "2560"
    assert facts.publisher == "Springer Science And Business Media Llc"


def test_perovskite_authors_and_venue() -> None:
    facts = record("s41467-019-10468-7.json").facts
    assert facts.authors is not None
    assert len(facts.authors) == 7
    first = facts.authors[0]
    assert first.name == "Shuxia Tao"
    assert first.given == "Shuxia"
    assert first.family == "Tao"
    assert first.orcid == "0000-0002-3658-8497"
    # Authors without an ORCID carry only their OMID, which is not a work id.
    assert facts.authors[1].name == "Ines Schmidt"
    assert facts.authors[1].orcid is None
    assert sum(1 for author in facts.authors if author.orcid) == 3
    venue = facts.venue
    assert venue is not None
    # OpenCitations Meta gives the wrong venue for this article; mapped as-is.
    assert venue.name == "Sociology Of Islam"
    assert venue.issns == ["2213-140X", "2213-1418"]


def test_adma_row() -> None:
    record_ = record("adma.201806590.json")
    assert record_.record_id == "br/062602624023"
    by_pid = {str(link.pid) for link in record_.links}
    assert by_pid == {
        "doi:10.1002/adma.201806590",
        "openalex:W2911923471",
        "pmid:30702785",
        "omid:br/062602624023",
    }
    facts = record_.facts
    assert facts.type is WorkType.ARTICLE
    assert str(facts.issued) == "2019-01-31"
    assert facts.publisher == "Wiley"
    venue = facts.venue
    assert venue is not None
    # Another known-wrong venue: an Advanced Materials article under
    # Movement Disorders; mapped faithfully, fusion decides.
    assert venue.name == "Movement Disorders"
    assert venue.issns == ["0885-3185", "1531-8257"]
    assert facts.pages == "1806590"
    assert facts.abstract is None
    assert facts.licenses is None


@pytest.mark.parametrize(
    ("name", "record_id"),
    [
        ("s41467-019-10468-7.json", "br/06501333097"),
        ("adma.201806590.json", "br/062602624023"),
    ],
)
def test_record_ids(name: str, record_id: str) -> None:
    assert record(name).record_id == record_id
