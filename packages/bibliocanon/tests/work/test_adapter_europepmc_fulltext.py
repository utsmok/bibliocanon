"""The Europe PMC full-text adapter against a trimmed real JATS document."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from bibliofabric.jats import JatsArticle, parse_jats

from bibliocanon.adapters.work.europepmc_fulltext import SOURCE, to_record
from bibliocanon.model import LinkKind
from bibliocanon.record import SourceRecord
from bibliocanon.work import WorkFacts

FIXTURES = Path(__file__).parent.parent / "fixtures" / "work" / "europepmc"
FETCHED_AT = datetime(2026, 12, 29, tzinfo=UTC)
DOCUMENT = FIXTURES / "pmc13895754-fulltext.xml"


def record() -> SourceRecord:
    return to_record(
        parse_jats(DOCUMENT.read_text()), fetched_at=FETCHED_AT, response_id=3
    )


def test_source_and_identifiers() -> None:
    record_ = record()
    assert SOURCE == "europepmc_fulltext"
    assert record_.source == SOURCE
    assert record_.record_id == "PMC13895754"
    assert record_.response_id == 3
    assert [(link.kind, str(link.pid)) for link in record_.links] == [
        (LinkKind.SAME, "doi:10.7554/elife.113717"),
        (LinkKind.SAME, "pmid:43227029"),
        (LinkKind.SAME, "pmcid:PMC13895754"),
    ]


def test_donates_byline_with_orcid_and_affiliations() -> None:
    facts = record().facts
    assert isinstance(facts, WorkFacts)
    authors = facts.authors
    assert authors is not None
    assert len(authors) == 8
    first = authors[0]
    assert (first.name, first.given, first.family) == (
        "Varun Ravishankar",
        "Varun",
        "Ravishankar",
    )
    assert first.orcid == "0009-0007-6890-6924"
    assert first.corresponding is False
    assert [(org.ror, org.name) for org in first.affiliations] == [
        (
            "02hwc1z56",
            "Laboratoire d'Ingénierie des Systèmes Macromoléculaires, CNRS, UMR 7255"
            " - Aix Marseille Université, 31 Chemin Joseph Aiguier Marseille France",
        )
    ]
    # Two cross-references, two affiliations.
    assert [org.ror for org in authors[1].affiliations] == ["029brtt94", "04zmssz18"]
    assert authors[3].orcid is None
    # The byline marks one author as corresponding, and the address stays out.
    assert [author.name for author in authors if author.corresponding] == [
        "Lucie Bergdoll"
    ]


def test_donates_references_funding_and_keywords() -> None:
    facts = record().facts
    assert isinstance(facts, WorkFacts)
    references = facts.references
    assert references is not None
    assert len(references) == 5
    assert (
        references[0].doi,
        references[0].first_author,
        references[0].year,
        references[0].venue,
        references[0].raw,
    ) == ("10.1126/sciimmunol.ade7652", "Baik, SH", 2023, "Science Immunology", None)
    assert references[2].doi == "10.1016/j.bbamem.2024.184329"

    funding = facts.funding
    assert funding is not None
    assert [
        (
            entry.funder_name,
            entry.award,
            [(pid.scheme, pid.value) for pid in entry.funder_ids],
        )
        for entry in funding
    ] == [
        ("Aix-Marseille Université", "AMX-21-PEP-022", [("ror", "035xkbk20")]),
        ("Agence Nationale de la Recherche", "ApoMito", [("ror", "00rbzpz17")]),
        ("National Institutes of Health", "ZIA HD000072-18", [("ror", "01cwqze88")]),
    ]
    assert facts.keywords == ["VDAC", "VBIT-4", "oligomerization", "Human"]


def test_title_dates_abstract_and_the_rest_stay_with_the_other_sources() -> None:
    facts = record().facts
    assert isinstance(facts, WorkFacts)
    assert facts.title is None
    assert facts.abstract is None
    assert facts.issued is None
    assert facts.published_online is None
    assert facts.type is None
    assert facts.venue is None
    assert facts.licenses is None
    assert facts.locations is None
    assert facts.is_oa is None
    assert facts.cited_by is None
    assert facts.metrics is None


def test_document_without_a_pmcid_is_rejected() -> None:
    article: JatsArticle = parse_jats(DOCUMENT.read_text())
    article = article.model_copy(
        update={"article_ids": {"doi": "10.7554/elife.113717"}}
    )
    with pytest.raises(ValueError, match="without a PMCID"):
        to_record(article, fetched_at=FETCHED_AT)
