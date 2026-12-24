"""Adapter tests for Crossref work records, against captured lab payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from bibliofabric.crossref import Work
from bibliofabric.crossref.unwrapper import CrossrefUnwrapper

from bibliocanon.adapters.work import crossref
from bibliocanon.article_kind import ArticleKind
from bibliocanon.model import LinkKind, OrgRef, PartialDate, Pid
from bibliocanon.record import SourceRecord
from bibliocanon.work import LocationKind, SourceMetrics, WorkFacts, WorkType

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
FIXTURES = Path(__file__).parent.parent / "fixtures" / "work" / "crossref"


def facts_of(record: SourceRecord) -> WorkFacts:
    """The work facts of ``record``; every fixture here describes a work."""
    facts = record.facts
    assert isinstance(facts, WorkFacts)
    return facts


def metrics_of(record: SourceRecord) -> SourceMetrics:
    """The source metrics of ``record``; every fixture here describes a work."""
    metrics = record.facts.metrics
    assert isinstance(metrics, SourceMetrics)
    return metrics


def record_of(name: str) -> SourceRecord:
    """Unwrap one captured Crossref response body the way the client does."""
    body = json.loads((FIXTURES / f"{name}.json").read_text())
    items = CrossrefUnwrapper().results(body)
    assert len(items) == 1
    return crossref.to_record(Work.model_validate(items[0]), fetched_at=FETCHED_AT)


def pid_of(record: SourceRecord, scheme: str, value: str) -> Pid:
    """Assert that ``scheme:value`` is a ``same`` pid of ``record``."""
    pid = Pid.of(scheme, value)
    assert pid is not None
    assert pid in record.same_pids()
    return pid


def test_journal_article_with_has_preprint_and_funders() -> None:
    record = record_of("tim-has-preprint-funders")
    facts = facts_of(record)
    metrics = metrics_of(record)

    assert record.source == "crossref"
    assert record.record_id == "10.1109/tim.2024.3436128"
    pid_of(record, "doi", "10.1109/tim.2024.3436128")

    preprint = [
        link
        for link in record.links
        if link.kind is LinkKind.VERSION and link.relation == "has-preprint"
    ]
    assert [(p.scheme, p.value) for p in (link.pid for link in preprint)] == [
        ("doi", "10.36227/techrxiv.171925703.37863481/v1")
    ]

    assert facts.title == (
        "A Survey on Channel Sounding Technologies and Measurements "
        "for UAV-Assisted Communications"
    )
    assert facts.type is WorkType.ARTICLE
    assert facts.source_type == "journal-article"
    assert facts.issued == PartialDate(year=2024)
    assert facts.published_print == PartialDate(year=2024)
    assert facts.published_online is None
    assert facts.venue is not None
    assert facts.venue.name == ("IEEE Transactions on Instrumentation and Measurement")
    assert facts.venue.issns == ["0018-9456", "1557-9662"]
    assert facts.pages == "1-24"
    assert facts.language is None

    # The Crossref ORCID arrives as a URL; the adapter reads the model's
    # ``orcid`` field and stores the bare normalized id.
    assert facts.authors is not None
    assert facts.authors[0].name == "Kai Mao"
    assert facts.authors[0].given == "Kai"
    assert facts.authors[0].family == "Mao"
    assert facts.authors[0].orcid == "0000-0001-6039-0520"

    assert facts.funding is not None
    assert {(f.funder_name, f.award) for f in facts.funding} == {
        ("National Natural Science Foundation of China", "62271250"),
        ("Key Technologies Research and Development Program of Jiangsu", "BE2022067"),
        ("Key Technologies Research and Development Program of Jiangsu", "BE2022067-1"),
        ("Key Technologies Research and Development Program of Jiangsu", "BE2022067-3"),
        ("Natural Science Foundation of Jiangsu Province", "BK20211182"),
    }
    nsfc = next(f for f in facts.funding if f.award == "62271250")
    assert [(p.scheme, p.value) for p in nsfc.funder_ids] == [
        ("doi", "10.13039/501100001809")
    ]

    assert facts.licenses is not None
    assert {license.raw for license in facts.licenses} == {
        "https://ieeexplore.ieee.org/Xplorehelp/downloads/license-information/IEEE.html",
        "https://doi.org/10.15223/policy-029",
        "https://doi.org/10.15223/policy-037",
    }

    assert metrics.cited_by_count == 131
    assert metrics.references_count == 172
    assert facts.retracted is None


def test_jats_abstract_and_print_online_dates() -> None:
    record = record_of("adma-funders-jats-abstract")
    facts = facts_of(record)
    metrics = metrics_of(record)

    assert record.record_id == "10.1002/adma.201806590"
    assert facts.title == (
        "3D\u2010Bioprinted Mini\u2010Brain: A Glioblastoma Model to Study "
        "Cellular Interactions and Therapeutics"
    )
    assert facts.subtitle is None
    assert facts.issued == PartialDate(year=2019, month=1, day=31)
    assert facts.published_online == PartialDate(year=2019, month=1, day=31)
    assert facts.published_print == PartialDate(year=2019, month=4)

    abstract = facts.abstract
    assert abstract is not None
    assert abstract.startswith("Glioblastoma")
    assert "<jats:" not in abstract

    assert facts.funding is not None
    assert {(f.funder_name, f.award) for f in facts.funding} == {
        ("Stichting voor de Technische Wetenschappen", None),
        ("KWF Kankerbestrijding", "15204"),
    }

    assert facts.language == "en"
    assert facts.pages == "1806590"
    assert facts.venue is not None
    assert facts.venue.name == "Advanced Materials"
    assert metrics.cited_by_count == 229
    assert metrics.references_count == 37


def test_book_chapter_is_part_of_and_license_dedup() -> None:
    record = record_of("springer-chapter-is-part-of")
    facts = facts_of(record)

    assert record.record_id == "10.1007/978-3-030-20062-6_3"
    pid_of(record, "doi", "10.1007/978-3-030-20062-6_3")
    parts = [
        link
        for link in record.links
        if link.kind is LinkKind.PART and link.relation == "is-part-of"
    ]
    assert [(p.scheme, p.value) for p in (link.pid for link in parts)] == [
        ("doi", "10.1007/978-3-030-20062-6")
    ]

    assert facts.type is WorkType.CHAPTER
    assert facts.source_type == "book-chapter"
    assert facts.issued == PartialDate(year=2019)
    assert facts.published_online == PartialDate(year=2019, month=9, day=20)
    assert facts.published_print == PartialDate(year=2019)
    assert facts.venue is not None
    assert facts.venue.name == (
        "Collaborative Curriculum Design for Sustainable Innovation and "
        "Teacher Learning"
    )
    assert facts.venue.issns == []
    assert facts.pages == "35-54"
    assert facts.language == "en"

    # The same CC-BY URL arrives for the ``tdm`` and ``vor`` content
    # versions; one license survives the dedup.
    assert facts.licenses is not None
    assert len(facts.licenses) == 1
    license = facts.licenses[0]
    assert license.spdx == "CC-BY-4.0"
    assert license.family == "cc-by"
    assert license.raw == "https://creativecommons.org/licenses/by/4.0"


def test_posted_content_preprint_with_supplement_and_reviews() -> None:
    record = record_of("egusphere-posted-content-supplement")
    facts = facts_of(record)

    assert record.record_id == "10.5194/egusphere-2024-1321"
    assert facts.type is WorkType.PREPRINT
    assert facts.source_type == "posted-content"
    assert facts.issued == PartialDate(year=2024, month=6, day=3)
    assert facts.title == "On the Estimation of Global Plant Water Requirement"

    supplements = [
        link
        for link in record.links
        if link.kind is LinkKind.SUPPLEMENT and link.relation == "is-supplemented-by"
    ]
    assert [(p.scheme, p.value) for p in (link.pid for link in supplements)] == [
        ("doi", "10.5194/egusphere-2024-1321-supplement")
    ]

    related = {
        (link.relation, link.pid.scheme, link.pid.value)
        for link in record.links
        if link.kind is LinkKind.RELATED
    }
    assert related == {
        ("has-review", "doi", "10.5194/egusphere-2024-1321-rc1"),
        ("has-review", "doi", "10.5194/egusphere-2024-1321-rc2"),
        ("has-review", "doi", "10.5194/egusphere-2024-1321-ac1"),
        ("has-review", "doi", "10.5194/egusphere-2024-1321-ac2"),
        ("has-review", "doi", "10.5194/egusphere-2024-1321-cc1"),
        ("has-review", "doi", "10.5194/egusphere-2024-1321-ac3"),
        ("has-comment", "doi", "10.5194/egusphere-2024-1321-cc1"),
        ("has-comment", "doi", "10.5194/egusphere-2024-1321-ac1"),
        ("has-comment", "doi", "10.5194/egusphere-2024-1321-ac2"),
        ("has-comment", "doi", "10.5194/egusphere-2024-1321-ac3"),
    }

    assert facts.licenses is not None
    assert facts.licenses[0].spdx == "CC-BY-4.0"

    assert facts.authors is not None
    assert facts.authors[0].name == "Yunfei Wang"
    affiliation_rors = {
        org.ror
        for author in facts.authors
        for org in author.affiliations
        if org.ror is not None
    }
    assert affiliation_rors == {"04ypx8c21", "006hf6230"}


@pytest.mark.parametrize(
    ("name", "doi"),
    [
        ("tim-has-preprint-funders", "10.1109/tim.2024.3436128"),
        ("adma-funders-jats-abstract", "10.1002/adma.201806590"),
        ("springer-chapter-is-part-of", "10.1007/978-3-030-20062-6_3"),
        ("egusphere-posted-content-supplement", "10.5194/egusphere-2024-1321"),
    ],
)
def test_own_doi_is_same(name: str, doi: str) -> None:
    record = record_of(name)
    pid_of(record, "doi", doi)


def payload_of(name: str) -> dict:
    """The captured payload of one fixture, for small offline variants.

    The newer fixtures are single-work responses, whose ``message`` is the
    work itself instead of an ``items`` list; only a work-list envelope
    reads through ``results``.
    """
    body = json.loads((FIXTURES / f"{name}.json").read_text())
    unwrapper = CrossrefUnwrapper()
    message = body.get("message")
    if isinstance(message, dict) and "items" in message:
        return unwrapper.results(body)[0]
    return unwrapper.item(body)


def record_payload(payload: dict) -> SourceRecord:
    return crossref.to_record(Work.model_validate(payload), fetched_at=FETCHED_AT)


def record_of_single(name: str) -> SourceRecord:
    return record_payload(payload_of(name))


def test_peerj_locations_skip_machine_links() -> None:
    record = record_of_single("peerj.4375")
    facts = facts_of(record)

    locations = facts.locations
    assert locations is not None
    # Every full-text link of the record is text-mining or similarity
    # checking, so only the two landing pages survive.
    assert [location.url for location in locations] == [
        "https://doi.org/10.7717/peerj.4375",
        "https://peerj.com/articles/4375",
    ]
    for location in locations:
        assert location.kind is LocationKind.PUBLISHER
        assert location.host == "PeerJ"
        assert location.host_org == OrgRef(name="PeerJ")
        assert location.pdf is False
    assert locations[0].primary is None
    assert locations[1].primary is True


def test_peerj_licenses_references_and_funding() -> None:
    record = record_of_single("peerj.4375")
    facts = facts_of(record)
    licenses = facts.licenses
    assert licenses is not None
    assert [license.family for license in licenses] == ["cc-by"]
    references = facts.references
    assert references is not None
    assert len(references) > 20
    with_doi = [ref for ref in references if ref.doi]
    assert all(ref.title is not None and ref.year is not None for ref in with_doi)
    texts = [ref for ref in references if ref.doi is None]
    assert texts and all(ref.raw is None and ref.title is not None for ref in texts)
    metrics = metrics_of(record)
    assert metrics.cited_by_count == 905
    assert metrics.references_count == 52
    # Key-only references the record carries without a DOI or a title
    # cannot map, so the reference list is shorter than the count.
    assert len(references) == 49


def test_peerj_subjects_are_empty() -> None:
    record = record_of_single("peerj.4375")
    assert facts_of(record).topics is None


def test_subject_terms_become_crossref_topics() -> None:
    payload = payload_of("adma-funders-jats-abstract")
    payload["subject"] = ["Neuroscience", "3D Printing", "neuroscience "]
    facts = facts_of(record_payload(payload))
    topics = facts.topics
    assert topics is not None
    assert [topic.name for topic in topics] == ["Neuroscience", "3D Printing"]
    assert all(topic.scheme == "crossref-subject" for topic in topics)
    assert all(topic.id is None and topic.score is None for topic in topics)


def test_tdm_licenses_are_dropped() -> None:
    # The chapter's CC-BY license arrives twice, as ``tdm`` and ``vor``;
    # the tdm restatement is dropped and the vor entry survives.
    record = record_of("springer-chapter-is-part-of")
    licenses = facts_of(record).licenses
    assert licenses is not None
    assert len(licenses) == 1
    assert licenses[0].spdx == "CC-BY-4.0"


def test_funding_gains_ror_ids() -> None:
    payload = payload_of("tim-has-preprint-funders")
    payload["funder"][0]["id"].append(
        {
            "id": "https://ror.org/04z8jg394",
            "id-type": "ROR",
            "asserted-by": "publisher",
        }
    )
    facts = facts_of(record_payload(payload))
    funding = facts.funding
    assert funding is not None
    nsfc = next(f for f in funding if f.award == "62271250")
    assert [(pid.scheme, pid.value) for pid in nsfc.funder_ids] == [
        ("doi", "10.13039/501100001809"),
        ("ror", "04z8jg394"),
    ]


def test_retraction_notice_prefers_a_publisher_notice() -> None:
    record = record_of_single("graphene-retracted-multiple-updates")
    facts = facts_of(record)
    assert facts.retracted is True
    # The publisher "withdrawal" entry names the record itself, which is
    # not a notice; the Retraction Watch retraction notice survives.
    assert facts.retraction_notice == "10.1016/s1872-5805(09)60010-x"


def test_retraction_watch_notice() -> None:
    record = record_of_single("csr-retraction-watch-retraction")
    facts = facts_of(record)
    assert facts.retracted is True
    assert facts.retraction_notice == "10.3109/02713683.2011.587751"


def test_not_retracted_records_carry_no_notice() -> None:
    record = record_of("tim-has-preprint-funders")
    facts = facts_of(record)
    assert facts.retracted is None
    assert facts.retraction_notice is None


def test_posted_content_thesis_is_a_dissertation() -> None:
    payload = payload_of("egusphere-posted-content-supplement")
    payload["subtype"] = "thesis"
    facts = facts_of(record_payload(payload))
    assert facts.type is WorkType.DISSERTATION
    payload["subtype"] = "preprint"
    assert facts_of(record_payload(payload)).type is WorkType.PREPRINT


def test_new_type_labels() -> None:
    payload = payload_of("springer-chapter-is-part-of")
    for source, expected in [
        ("book-part", WorkType.CHAPTER),
        ("book-section", WorkType.CHAPTER),
        ("reference-entry", WorkType.CHAPTER),
        ("data-paper", WorkType.ARTICLE),
        ("proceedings-series", WorkType.PROCEEDINGS),
        ("correction", WorkType.ERRATUM),
        ("addendum", WorkType.ERRATUM),
    ]:
        payload["type"] = source
        assert facts_of(record_payload(payload)).type is expected


def test_journal_article_without_a_subtype_only_implies_research() -> None:
    facts = facts_of(record_of_single("peerj.4375"))
    assert facts.article_kind is ArticleKind.RESEARCH
    assert facts.article_kind_approximate is True


@pytest.mark.parametrize(
    ("source_type", "subtype", "kind", "approximate"),
    [
        ("journal-article", "letter", ArticleKind.LETTER, False),
        ("journal-article", "editorial", ArticleKind.EDITORIAL, False),
        ("journal-article", "correction", ArticleKind.CORRECTION, False),
        ("journal-article", "rapid-communication", ArticleKind.RESEARCH, False),
        ("posted-content", None, ArticleKind.RESEARCH, True),
        ("proceedings-article", None, ArticleKind.RESEARCH, True),
        ("book-chapter", None, None, None),
        ("book", None, None, None),
    ],
)
def test_subtypes_and_types_that_carry_a_role(
    source_type, subtype, kind, approximate
) -> None:
    payload = payload_of("peerj.4375")
    payload["type"] = source_type
    payload["subtype"] = subtype
    facts = facts_of(record_payload(payload))
    assert facts.article_kind is kind
    assert facts.article_kind_approximate is approximate
