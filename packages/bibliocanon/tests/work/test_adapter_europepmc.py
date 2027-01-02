"""Europe PMC adapter tests against captured payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from bibliofabric.europepmc.models import Article

from bibliocanon.adapters.work.europepmc import to_record
from bibliocanon.article_kind import ArticleKind
from bibliocanon.model import LinkKind
from bibliocanon.work import LocationKind, WorkFacts, WorkType

FIXTURES = Path(__file__).parent.parent / "fixtures" / "work" / "europepmc"
FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)


def record(name: str):
    article = Article.model_validate(json.loads((FIXTURES / name).read_text()))
    return to_record(article, fetched_at=FETCHED_AT)


@pytest.mark.parametrize(
    ("label", "work_type"),
    [
        ("journal article", WorkType.ARTICLE),
        ("research-article", WorkType.ARTICLE),
        ("review", WorkType.REVIEW),
        ("preprint", WorkType.PREPRINT),
        ("weather report", WorkType.OTHER),
    ],
)
def test_type_labels_map_to_work_types(label: str, work_type: WorkType) -> None:
    article = Article.model_validate(
        {
            "source": "MED",
            "id": "1",
            "title": "T",
            "pubTypeList": {"pubType": [label]},
        }
    )
    facts = to_record(article, fetched_at=FETCHED_AT).facts
    assert isinstance(facts, WorkFacts)
    assert facts.type is work_type


def test_perovskite_entry() -> None:
    record_ = record("s41467-019-10468-7.json")
    assert record_.source == "europepmc"
    assert record_.record_id == "MED:31189871"
    by_pid = {str(link.pid): link.kind for link in record_.links}
    assert by_pid["doi:10.1038/s41467-019-10468-7"] is LinkKind.SAME
    assert by_pid["pmid:31189871"] is LinkKind.SAME
    assert by_pid["pmcid:PMC6561953"] is LinkKind.SAME
    facts = record_.facts
    assert facts.title == (
        "Absolute energy level positions in tin- and lead-based halide perovskites."
    )
    # The first pubType label that maps decides; "Research Support..." does not.
    assert facts.type is WorkType.ARTICLE
    assert facts.source_type == "research-article"
    assert str(facts.issued) == "2019-06-01"
    assert str(facts.published_online) == "2019-06-12"
    venue = facts.venue
    assert venue is not None
    assert venue.name == "Nature communications"
    assert venue.issns == ["2041-1723"]
    assert facts.volume == "10"
    assert facts.issue == "1"
    assert facts.pages == "2560"
    assert facts.language == "en"
    assert facts.abstract is not None
    assert facts.abstract.startswith("Metal halide perovskites are promising")
    assert facts.licenses is not None
    assert facts.licenses[0].raw == "cc by"
    assert facts.licenses[0].family == "cc-by"
    assert facts.licenses[0].spdx is None
    metrics = facts.metrics
    assert metrics is not None
    assert metrics.cited_by_count == 245
    assert facts.publisher is None
    assert facts.retracted is None


def test_perovskite_authors() -> None:
    facts = record("s41467-019-10468-7.json").facts
    assert facts.authors is not None
    assert len(facts.authors) == 7
    first = facts.authors[0]
    assert first.name == "Shuxia Tao"
    assert first.given == "Shuxia"
    assert first.family == "Tao"
    assert first.orcid == "0000-0002-3658-8497"
    assert sum(1 for author in facts.authors if author.orcid) == 3


def test_adma_entry() -> None:
    record_ = record("adma.201806590.json")
    assert record_.record_id == "MED:30702785"
    by_pid = {str(link.pid) for link in record_.links}
    assert by_pid == {"doi:10.1002/adma.201806590", "pmid:30702785"}
    facts = record_.facts
    assert facts.type is WorkType.ARTICLE
    assert facts.source_type == "Journal Article"
    assert str(facts.issued) == "2019-04-01"
    assert str(facts.published_online) == "2019-01-31"
    venue = facts.venue
    assert venue is not None
    assert venue.name == "Advanced materials (Deerfield Beach, Fla.)"
    assert venue.issns == ["0935-9648", "1521-4095"]
    assert facts.pages == "e1806590"
    assert facts.licenses is None
    funding = facts.funding
    assert funding is not None
    assert [(entry.funder_name, entry.award) for entry in funding] == [
        ("KWF Kankerbestrijding", "15204"),
        ("Stichting voor de Technische Wetenschappen", None),
        ("Dutch Cancer Society", "15204"),
        ("Dutch Technology Foundation", None),
    ]


def test_review_beats_the_generic_journal_article() -> None:
    record_ = record("review-med-43121074.json")
    facts = record_.facts
    assert facts.type is WorkType.REVIEW
    assert facts.source_type == "Review"
    assert facts.is_oa is True
    assert facts.keywords == [
        "Obesity",
        "Type 2 diabetes mellitus",
        "metabolic syndrome",
        "Endoscopic Sleeve Gastroplasty",
    ]
    topics = facts.topics or []
    assert topics
    assert all(topic.scheme == "mesh" for topic in topics)
    assert any(topic.name == "Obesity" for topic in topics)
    locations = {location.url: location for location in facts.locations or []}
    doi = locations["https://doi.org/10.1111/cob.70129"]
    assert doi.pdf is False
    assert doi.kind is LocationKind.PUBLISHER
    assert doi.host == "DOI"
    assert doi.is_oa is False
    epmc = locations["https://europepmc.org/articles/PMC13824734"]
    assert epmc.kind is LocationKind.AGGREGATOR
    assert epmc.host == "Europe_PMC"
    assert epmc.is_oa is True
    assert epmc.pdf is False
    pdf = locations["https://europepmc.org/articles/PMC13824734?pdf=render"]
    assert pdf.pdf is True
    assert pdf.is_oa is True
    author = facts.authors[0]
    assert author.affiliations
    assert author.affiliations[0].ror is None
    assert author.affiliations[0].name


def test_publication_types_state_the_role() -> None:
    research = record("adma.201806590.json").facts
    assert research.article_kind is ArticleKind.RESEARCH
    assert research.article_kind_approximate is True
    # "Review" and "Systematic Review" beat the generic "Journal Article".
    review = record("review-med-43121074.json").facts
    assert review.article_kind is ArticleKind.REVIEW
    assert review.article_kind_approximate is False


@pytest.mark.parametrize(
    ("pub_types", "kind", "approximate"),
    [
        (["Editorial", "Comment", "Journal Article"], ArticleKind.EDITORIAL, False),
        # PubMed files a letter with a comment; the letter ranks first.
        (["Letter", "Comment", "Journal Article"], ArticleKind.LETTER, False),
        (["Letter", "Journal Article"], ArticleKind.LETTER, False),
        (["Comment", "Journal Article"], ArticleKind.COMMENT, False),
        (
            ["Case Reports", "Research Support, Non-U.S. Gov't", "Journal Article"],
            ArticleKind.CASE_REPORT,
            False,
        ),
        (["Practice Guideline", "Journal Article"], ArticleKind.GUIDELINE, False),
        (["Published Erratum"], ArticleKind.CORRECTION, False),
        (["News"], ArticleKind.NEWS, False),
        (
            ["Research Support, Non-U.S. Gov't", "research-article", "Journal Article"],
            ArticleKind.RESEARCH,
            True,
        ),
        (["Preprint"], ArticleKind.RESEARCH, True),
        (["Biography"], ArticleKind.OTHER, True),
        ([], None, None),
    ],
)
def test_kind_of_several_publication_types(pub_types, kind, approximate) -> None:
    article = Article.model_validate(
        {
            "source": "MED",
            "id": "1",
            "title": "T",
            "pubTypeList": {"pubType": pub_types},
        }
    )
    facts = to_record(article, fetched_at=FETCHED_AT).facts
    assert isinstance(facts, WorkFacts)
    assert facts.article_kind is kind
    assert facts.article_kind_approximate is approximate
