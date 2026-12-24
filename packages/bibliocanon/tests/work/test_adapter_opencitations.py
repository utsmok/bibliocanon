"""OpenCitations adapter tests against captured payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from bibliofabric.opencitations.models import Citation, MetadataRecord

from bibliocanon import cluster
from bibliocanon.adapters.work.opencitations import (
    SOURCE,
    TYPES,
    OpenCitationsWork,
    to_record,
)
from bibliocanon.article_kind import ArticleKind
from bibliocanon.model import LinkKind
from bibliocanon.work import WorkFacts, WorkType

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


def index_work(name: str, citations: str, references: str):
    """One Meta row wrapped with the Index rows the fetcher pairs it with."""
    row = MetadataRecord.model_validate(json.loads((FIXTURES / name).read_text()))
    work = OpenCitationsWork(
        meta=row,
        citations=[
            Citation.model_validate(entry)
            for entry in json.loads((FIXTURES / citations).read_text())
        ],
        references=[
            Citation.model_validate(entry)
            for entry in json.loads((FIXTURES / references).read_text())
        ],
    )
    return to_record(work, fetched_at=FETCHED_AT)


def test_index_references_and_citations() -> None:
    record_ = index_work(
        "adma.201806590.json",
        "adma-index-citations.json",
        "adma-index-references.json",
    )
    facts = record_.facts
    metrics = facts.metrics
    assert metrics is not None
    assert metrics.references_count == 5
    assert metrics.cited_by_count == 5

    references = facts.references
    assert references is not None
    assert len(references) == 5
    first = references[0]
    assert first.doi == "10.1158/0008-5472.can-16-0144"
    assert [str(pid) for pid in first.ids] == ["omid:br/061202085383"]

    cited_by = facts.cited_by
    assert cited_by is not None
    assert len(cited_by) == 5
    assert cited_by[0].doi == "10.3390/cells14080562"
    assert [str(pid) for pid in cited_by[0].ids] == ["omid:br/06010127379"]

    # The record's own row still maps the Meta fields unchanged.
    assert record_.record_id == "br/062602624023"
    assert facts.title.startswith("3D‐Bioprinted Mini‐Brain")


def test_bare_meta_row_has_no_citation_metrics() -> None:
    record_ = record("adma.201806590.json")
    facts = record_.facts
    assert facts.references is None
    assert facts.cited_by is None
    assert facts.metrics is None


def test_multi_doi_row_marks_only_its_own_doi_same() -> None:
    # The PeerJ Meta row folds the work, its preprint, and a republication
    # under one OMID; only the row's first (or asked-for) DOI names the
    # record, and Work clustering never merges two values of the unique
    # doi scheme.
    record_ = record("peerj.4375.json")
    by_pid = {str(link.pid): link.kind for link in record_.links}
    assert by_pid["doi:10.7717/peerj.4375"] is LinkKind.SAME
    assert by_pid["pmid:29456894"] is LinkKind.SAME
    assert by_pid["omid:br/060302051706"] is LinkKind.SAME
    assert by_pid["openalex:W2741809807"] is LinkKind.SAME
    # The preprint suffix names a preprint, so it is another version.
    assert by_pid["doi:10.7287/peerj.preprints.3160v1"] is LinkKind.VERSION
    # The republication lives under another journal's registration prefix.
    assert by_pid["doi:10.24108/010708"] is LinkKind.RELATED


def test_requested_doi_beats_the_first_listed() -> None:
    row = MetadataRecord(id="doi:10.7287/peerj.preprints.3160v1 doi:10.7717/peerj.4375")
    work = OpenCitationsWork(meta=row, requested="10.7717/peerj.4375")
    by_pid = {
        str(link.pid): link.kind
        for link in to_record(work, fetched_at=FETCHED_AT).links
    }
    assert by_pid["doi:10.7717/peerj.4375"] is LinkKind.SAME
    assert by_pid["doi:10.7287/peerj.preprints.3160v1"] is LinkKind.VERSION

    row = MetadataRecord(id="doi:10.24108/010708 doi:10.7717/peerj.4375")
    work = OpenCitationsWork(meta=row, requested="10.7717/peerj.4375")
    by_pid = {
        str(link.pid): link.kind
        for link in to_record(work, fetched_at=FETCHED_AT).links
    }
    assert by_pid["doi:10.7717/peerj.4375"] is LinkKind.SAME
    assert by_pid["doi:10.24108/010708"] is LinkKind.RELATED


def test_peerj_preprint_and_republication_link_without_merging(make_record) -> None:
    record_ = record("peerj.4375.json")
    groups = cluster(
        [
            make_record(
                "crossref", "10.7717/peerj.4375", same=["doi:10.7717/peerj.4375"]
            ),
            make_record(
                "datacite", "3160v1", same=["doi:10.7287/peerj.preprints.3160v1"]
            ),
            record_,
        ]
    )
    assert len(groups) == 2
    work, preprint = groups
    assert work.canonical_id == "urn:biblio:work:doi:10.7717/peerj.4375"
    assert preprint.canonical_id == "urn:biblio:work:doi:10.7287/peerj.preprints.3160v1"
    assert [(link.kind, str(link.pid), link.sources) for link in work.links] == [
        (LinkKind.RELATED, "doi:10.24108/010708", ["opencitations"]),
        (LinkKind.VERSION, "doi:10.7287/peerj.preprints.3160v1", ["opencitations"]),
    ]
    assert work.identity_conflicts == []


def test_meta_types_carry_a_role() -> None:
    for name in (
        "adma.201806590.json",
        "peerj.4375.json",
        "s41467-019-10468-7.json",
    ):
        facts = record(name).facts
        assert facts.article_kind is ArticleKind.RESEARCH
        assert facts.article_kind_approximate is True
    row = json.loads((FIXTURES / "peerj.4375.json").read_text())
    for meta_type, kind in (
        ("editorial", ArticleKind.EDITORIAL),
        ("letter", ArticleKind.LETTER),
    ):
        row["type"] = meta_type
        facts = to_record(
            MetadataRecord.model_validate(row), fetched_at=FETCHED_AT
        ).facts
        assert isinstance(facts, WorkFacts)
        assert facts.article_kind is kind
        assert facts.article_kind_approximate is False
