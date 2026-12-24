"""Adapter tests for OpenAIRE research products, against captured lab payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

from bibliofabric.openaire import ResearchProduct
from bibliofabric.openaire.unwrapper import OpenAireUnwrapper

from bibliocanon.adapters.work import openaire
from bibliocanon.article_kind import ArticleKind
from bibliocanon.model import LinkKind, PartialDate, Pid
from bibliocanon.record import SourceRecord
from bibliocanon.work import (
    LocationKind,
    OaStatus,
    SourceMetrics,
    WorkFacts,
    WorkType,
)

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
FIXTURES = Path(__file__).parent.parent / "fixtures" / "work" / "openaire"


def facts_of(record: SourceRecord) -> WorkFacts:
    """The work facts of ``record``; every fixture here describes a work."""
    facts = record.facts
    assert isinstance(facts, WorkFacts)
    return facts


def metrics_of(record: SourceRecord) -> SourceMetrics:
    """The source metrics of ``record``; every fixture here describes a work."""
    metrics = facts_of(record).metrics
    assert isinstance(metrics, SourceMetrics)
    return metrics


def record_of(name: str) -> SourceRecord:
    """Unwrap one captured OpenAIRE response body the way the client does."""
    body = json.loads((FIXTURES / f"{name}.json").read_text())
    results = OpenAireUnwrapper().results(body)
    assert len(results) == 1
    return openaire.to_record(
        ResearchProduct.model_validate(results[0]), fetched_at=FETCHED_AT
    )


def pid_of(record: SourceRecord, scheme: str, value: str) -> Pid:
    pid = Pid.of(scheme, value)
    assert pid is not None
    assert pid in record.same_pids()
    return pid


def version_links(record: SourceRecord) -> set[tuple[str, str]]:
    return {
        (link.pid.scheme, link.pid.value)
        for link in record.links
        if link.kind is LinkKind.VERSION
    }


def test_article_folds_the_arxiv_preprint_into_versions() -> None:
    record = record_of("s41467-019-10468-7-folded")
    facts = facts_of(record)
    metrics = metrics_of(record)

    assert record.source == "openaire"
    assert record.record_id == "doi_dedup___::c4cf87eb7d8c0650001863f53dbea076"
    pid_of(record, "openaire", "doi_dedup___::c4cf87eb7d8c0650001863f53dbea076")
    pid_of(record, "doi", "10.1038/s41467-019-10468-7")

    # Two top-level DOIs, so the primary comes from the first non-preprint
    # instance; the arXiv DOI, the arXiv id, the PMID, the PMCID, and the
    # two MAG ids all name other versions of the folded family.
    assert version_links(record) == {
        ("doi", "10.48550/arxiv.1902.06646"),
        ("arxiv", "1902.06646"),
        ("pmid", "31189871"),
        ("pmcid", "PMC6561953"),
        ("mag", "3099070741"),
        ("mag", "2952776339"),
    }

    assert facts.title == (
        "Absolute energy level positions in tin- and lead-based halide perovskites"
    )
    assert facts.type is WorkType.ARTICLE
    assert facts.source_type == "Article"
    assert facts.issued == PartialDate(year=2019, month=6, day=12)
    assert facts.venue is not None
    assert facts.venue.name == "Nature Communications"
    assert facts.venue.issns == ["2041-1723"]
    assert facts.venue.issn_l is None
    assert facts.volume == "10"
    assert facts.publisher == "Springer Science and Business Media LLC"
    assert facts.language == "en"

    abstract = facts.abstract
    assert abstract is not None
    assert abstract.startswith("Metal halide perovskites are promising")
    assert "<jats:" not in abstract

    assert facts.authors is not None
    assert len(facts.authors) == 7
    tao = facts.authors[0]
    assert tao.name == "Shuxia Tao"
    assert tao.orcid == "0000-0002-3658-8497"
    assert tao.orcid_pending is False
    schmidt = facts.authors[1]
    assert schmidt.name == "Ines Schmidt"
    assert schmidt.orcid == "0000-0003-0185-6890"
    assert schmidt.orcid_pending is True
    assert sum(author.orcid_pending for author in facts.authors) == 3

    assert facts.licenses is not None
    assert {(license.raw, license.family) for license in facts.licenses} == {
        ("CC BY", "cc-by"),
        ("http://arxiv.org/licenses/nonexclusive-distrib/1.0/", None),
    }

    # The only project's code is "unidentified", which is not an award.
    assert facts.funding is not None
    assert len(facts.funding) == 1
    assert facts.funding[0].funder_name == "Deutsche Forschungsgemeinschaft"
    assert facts.funding[0].award is None
    assert facts.funding[0].funder_ids == []

    assert metrics.cited_by_count == 724
    assert metrics.oa_status == "gold"


def test_zenodo_concept_product_picks_the_first_instance_doi() -> None:
    record = record_of("zenodo-concept-versions")
    facts = facts_of(record)
    metrics = metrics_of(record)

    assert record.record_id == "doi_dedup___::3db75eec5db3ddafd8f1d8cf41a1669b"
    pid_of(record, "openaire", "doi_dedup___::3db75eec5db3ddafd8f1d8cf41a1669b")
    # Two top-level DOIs: the concept DOI on the first instance wins, the
    # version DOI becomes a version link, and the ``oai`` identifier is
    # not a scheme bibliocanon keeps.
    pid_of(record, "doi", "10.5281/zenodo.10465265")
    assert version_links(record) == {("doi", "10.5281/zenodo.10465264")}

    assert facts.title == (
        "Extending Refactoring Detection to Kotlin: A Dataset and Comparative Study"
    )
    assert facts.type is WorkType.DATASET
    assert facts.source_type == "Dataset"
    assert facts.issued == PartialDate(year=2024, month=1, day=6)
    assert facts.publisher == "Zenodo"
    assert facts.venue is None
    assert facts.language is None

    assert facts.authors is not None
    assert len(facts.authors) == 4
    hemati = facts.authors[0]
    assert hemati.name == "Iman Hemati Moghadam"
    assert hemati.given == "Iman"
    assert hemati.family == "Hemati Moghadam"
    assert hemati.orcid == "0000-0002-5478-9858"
    assert hemati.orcid_pending is True
    assert all(author.orcid_pending for author in facts.authors)
    # OpenAIRE inverted this name's own given/family fields; the adapter
    # reads the fields as the source states them.
    assert facts.authors[3].name == "Zaytsev Vadim"

    assert facts.licenses is not None
    assert len(facts.licenses) == 1
    assert facts.licenses[0].raw == "CC BY"
    assert facts.licenses[0].family == "cc-by"
    assert facts.licenses[0].spdx is None

    assert facts.funding is None
    assert metrics.cited_by_count == 0
    # Zenodo gives no open access color, so metrics keep no oa_status label.
    assert metrics.oa_status is None


def test_subjects_become_keywords_and_scheme_topics() -> None:
    record = record_of("s41467-019-10468-7-folded")
    facts = facts_of(record)

    assert facts.keywords == [
        "Science",
        "Q",
        "Materials Science",
        "Materials Science (cond-mat.mtrl-sci)",
        "Article",
    ]
    assert [(topic.name, topic.scheme) for topic in facts.topics or []] == [
        ("Physical sciences", "fos"),
        ("02 engineering and technology", "fos"),
        ("0210 nano-technology", "fos"),
        ("7. Clean energy", "sdg"),
    ]


def test_instances_become_locations() -> None:
    facts = facts_of(record_of("s41467-019-10468-7-folded"))
    locations = {location.url: location for location in facts.locations or []}

    pdf = locations["https://www.nature.com/articles/s41467-019-10468-7.pdf"]
    assert pdf.pdf is True
    assert pdf.kind is LocationKind.PUBLISHER
    assert pdf.host == "Nature Communications"
    assert pdf.license is not None
    assert pdf.license.raw == "CC BY"
    assert pdf.is_oa is True

    arxiv = locations["http://arxiv.org/abs/1902.06646"]
    assert arxiv.pdf is False
    assert arxiv.kind is LocationKind.PREPRINT
    assert arxiv.host == "arXiv.org e-Print Archive"
    assert arxiv.is_oa is True

    # dx.doi.org collapses onto the earlier https://doi.org/ entry for the same DOI.
    assert "http://dx.doi.org/10.1038/s41467-019-10468-7" not in locations
    doi = locations["https://doi.org/10.1038/s41467-019-10468-7"]
    assert doi.kind is LocationKind.PUBLISHER
    assert doi.host == "Nature Communications"
    assert doi.license is not None
    assert doi.license.raw == "CC BY"
    assert doi.is_oa is True

    unknown = locations["https://dx.doi.org/10.48550/arxiv.1902.06646"]
    assert unknown.kind is LocationKind.REPOSITORY
    assert unknown.host == "Unknown Repository"
    assert unknown.is_oa is None


def test_open_access_color_sets_the_status_under_the_open_gate() -> None:
    facts = facts_of(record_of("s41467-019-10468-7-folded"))
    assert facts.is_oa is True
    assert facts.oa_status is OaStatus.GOLD
    assert metrics_of(record_of("s41467-019-10468-7-folded")).access_right == "open"

    # The Zenodo dataset has no color and no diamond flag; open stays bare.
    zenodo = facts_of(record_of("zenodo-concept-versions"))
    assert zenodo.oa_status is None

    assert [(topic.name, topic.scheme) for topic in zenodo.topics or []] == [
        (
            "0202 electrical engineering, electronic engineering, information engineering",
            "fos",
        ),
        ("02 engineering and technology", "fos"),
    ]


def _product(**fields: object) -> SourceRecord:
    """One minimal in-memory product for the mappings no fixture carries."""
    payload: dict[str, object] = {
        "id": "openaire____::test",
        "mainTitle": "Test",
        "type": "publication",
        "bestAccessRight": {"label": "OPEN", "code": "c_abf2"},
    }
    payload.update(fields)
    return openaire.to_record(
        ResearchProduct.model_validate(payload), fetched_at=FETCHED_AT
    )


def test_diamond_journal_and_closed_access() -> None:
    diamond = _product(isInDiamondJournal=True, openAccessColor="gold")
    facts = facts_of(diamond)
    assert facts.oa_status is OaStatus.DIAMOND

    closed = _product(bestAccessRight={"label": "CLOSED", "code": "c_16ec"})
    facts = facts_of(closed)
    assert facts.is_oa is False
    assert facts.oa_status is OaStatus.CLOSED
    assert metrics_of(closed).access_right == "closed"


def test_review_data_paper_and_documentation_types() -> None:
    assert facts_of(_product(instances=[{"type": "Review"}])).type is WorkType.REVIEW
    assert (
        facts_of(_product(instances=[{"type": "Data paper"}])).type is WorkType.ARTICLE
    )
    assert (
        facts_of(_product(instances=[{"type": "Technical documentation"}])).type
        is WorkType.REPORT
    )


def test_project_acronym_names_the_funder_without_one() -> None:
    record = _product(projects=[{"code": "unidentified", "acronym": "NANOA"}])
    facts = facts_of(record)
    assert facts.funding is not None
    assert facts.funding[0].funder_name == "NANOA"


def test_mesh_scheme_subject_becomes_a_mesh_topic() -> None:
    record = _product(
        subjects=[{"subject": {"scheme": "MeSH", "value": "Neurons"}}],
    )
    facts = facts_of(record)
    assert facts.keywords is None
    assert [(topic.name, topic.scheme) for topic in facts.topics or []] == [
        ("Neurons", "mesh")
    ]


def test_diamond_journal_article() -> None:
    facts = facts_of(record_of("diamond-article"))
    assert facts.is_oa is True
    assert facts.oa_status is OaStatus.DIAMOND


def test_review_instance_types_the_record_as_a_review() -> None:
    facts = facts_of(record_of("review-article"))
    assert facts.type is WorkType.REVIEW
    assert facts.source_type == "Review"


def test_semicolon_joined_keywords_split() -> None:
    record = _product(
        subjects=[
            {
                "subject": {
                    "scheme": "keyword",
                    "value": "Citation;License;; Scholarly communication",
                }
            },
            {"subject": {"scheme": "keyword", "value": "plain keyword"}},
        ],
    )
    facts = facts_of(record)
    assert facts.keywords == [
        "Citation",
        "License",
        "Scholarly communication",
        "plain keyword",
    ]


def test_unknown_access_right_is_not_closed() -> None:
    # UNKNOWN, UNDETERMINED, and NOT AVAILABLE carry no verdict; mapping
    # them to CLOSED would hide works that might be open.
    unknown = _product(bestAccessRight={"label": "UNKNOWN", "code": "c_abf2"})
    facts = facts_of(unknown)
    assert facts.oa_status is None
    assert facts.is_oa is None
    assert facts.metrics is not None
    assert facts.metrics.access_right == "unknown"
    assert facts.metrics.oa_status is None


def test_metrics_keep_the_open_access_color() -> None:
    record = _product(
        bestAccessRight={"label": "OPEN", "code": "c_abf2"}, openAccessColor="green"
    )
    metrics = metrics_of(record)
    assert metrics.access_right == "open"
    assert metrics.oa_status == "green"


def test_instance_types_carry_a_role() -> None:
    article = facts_of(record_of("diamond-article"))
    assert article.article_kind is ArticleKind.RESEARCH
    assert article.article_kind_approximate is True
    review = facts_of(record_of("review-article"))
    assert review.article_kind is ArticleKind.REVIEW
    assert review.article_kind_approximate is False
    # The folded product takes the type of its version of record.
    folded = facts_of(record_of("s41467-019-10468-7-folded"))
    assert folded.article_kind is ArticleKind.RESEARCH
    assert folded.article_kind_approximate is True
    other = facts_of(_product(instances=[{"type": "Other literature type"}]))
    assert other.article_kind is None
    assert other.article_kind_approximate is None
