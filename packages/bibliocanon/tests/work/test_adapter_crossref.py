"""Adapter tests for Crossref work records, against captured lab payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from bibliocanon.adapters.work import crossref
from bibliocanon.model import LinkKind, PartialDate, Pid
from bibliocanon.record import SourceRecord
from bibliocanon.work import SourceMetrics, WorkFacts, WorkType
from bibliofabric.crossref import Work
from bibliofabric.crossref.unwrapper import CrossrefUnwrapper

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
