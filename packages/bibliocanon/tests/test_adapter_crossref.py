"""Adapter tests for Crossref work records, against captured lab payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from bibliocanon.adapters import crossref
from bibliocanon.model import LinkKind, PartialDate, Pid, SourceRecord, WorkType
from bibliofabric.crossref import Work
from bibliofabric.crossref.unwrapper import CrossrefUnwrapper

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
FIXTURES = Path(__file__).parent / "fixtures" / "crossref"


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

    assert record.facts.title == (
        "A Survey on Channel Sounding Technologies and Measurements "
        "for UAV-Assisted Communications"
    )
    assert record.facts.type is WorkType.ARTICLE
    assert record.facts.source_type == "journal-article"
    assert record.facts.issued == PartialDate(year=2024)
    assert record.facts.published_print == PartialDate(year=2024)
    assert record.facts.published_online is None
    assert record.facts.venue is not None
    assert record.facts.venue.name == (
        "IEEE Transactions on Instrumentation and Measurement"
    )
    assert record.facts.venue.issns == ["0018-9456", "1557-9662"]
    assert record.facts.pages == "1-24"
    assert record.facts.language is None

    # The Crossref ORCID arrives as a URL; the adapter reads the model's
    # ``orcid`` field and stores the bare normalized id.
    assert record.facts.authors is not None
    assert record.facts.authors[0].name == "Kai Mao"
    assert record.facts.authors[0].given == "Kai"
    assert record.facts.authors[0].family == "Mao"
    assert record.facts.authors[0].orcid == "0000-0001-6039-0520"

    assert record.facts.funding is not None
    assert {(f.funder_name, f.award) for f in record.facts.funding} == {
        ("National Natural Science Foundation of China", "62271250"),
        ("Key Technologies Research and Development Program of Jiangsu", "BE2022067"),
        ("Key Technologies Research and Development Program of Jiangsu", "BE2022067-1"),
        ("Key Technologies Research and Development Program of Jiangsu", "BE2022067-3"),
        ("Natural Science Foundation of Jiangsu Province", "BK20211182"),
    }
    nsfc = next(f for f in record.facts.funding if f.award == "62271250")
    assert [(p.scheme, p.value) for p in nsfc.funder_ids] == [
        ("doi", "10.13039/501100001809")
    ]

    assert record.facts.licenses is not None
    assert {license.raw for license in record.facts.licenses} == {
        "https://ieeexplore.ieee.org/Xplorehelp/downloads/license-information/IEEE.html",
        "https://doi.org/10.15223/policy-029",
        "https://doi.org/10.15223/policy-037",
    }

    assert record.facts.metrics is not None
    assert record.facts.metrics.cited_by_count == 131
    assert record.facts.metrics.references_count == 172
    assert record.facts.retracted is None


def test_jats_abstract_and_print_online_dates() -> None:
    record = record_of("adma-funders-jats-abstract")

    assert record.record_id == "10.1002/adma.201806590"
    assert record.facts.title == (
        "3D\u2010Bioprinted Mini\u2010Brain: A Glioblastoma Model to Study "
        "Cellular Interactions and Therapeutics"
    )
    assert record.facts.subtitle is None
    assert record.facts.issued == PartialDate(year=2019, month=1, day=31)
    assert record.facts.published_online == PartialDate(year=2019, month=1, day=31)
    assert record.facts.published_print == PartialDate(year=2019, month=4)

    abstract = record.facts.abstract
    assert abstract is not None
    assert abstract.startswith("Glioblastoma")
    assert "<jats:" not in abstract

    assert record.facts.funding is not None
    assert {(f.funder_name, f.award) for f in record.facts.funding} == {
        ("Stichting voor de Technische Wetenschappen", None),
        ("KWF Kankerbestrijding", "15204"),
    }

    assert record.facts.language == "en"
    assert record.facts.pages == "1806590"
    assert record.facts.venue is not None
    assert record.facts.venue.name == "Advanced Materials"
    assert record.facts.metrics is not None
    assert record.facts.metrics.cited_by_count == 229
    assert record.facts.metrics.references_count == 37


def test_book_chapter_is_part_of_and_license_dedup() -> None:
    record = record_of("springer-chapter-is-part-of")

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

    assert record.facts.type is WorkType.CHAPTER
    assert record.facts.source_type == "book-chapter"
    assert record.facts.issued == PartialDate(year=2019)
    assert record.facts.published_online == PartialDate(year=2019, month=9, day=20)
    assert record.facts.published_print == PartialDate(year=2019)
    assert record.facts.venue is not None
    assert record.facts.venue.name == (
        "Collaborative Curriculum Design for Sustainable Innovation and "
        "Teacher Learning"
    )
    assert record.facts.venue.issns == []
    assert record.facts.pages == "35-54"
    assert record.facts.language == "en"

    # The same CC-BY URL arrives for the ``tdm`` and ``vor`` content
    # versions; one license survives the dedup.
    assert record.facts.licenses is not None
    assert len(record.facts.licenses) == 1
    license = record.facts.licenses[0]
    assert license.spdx == "CC-BY-4.0"
    assert license.family == "cc-by"
    assert license.raw == "https://creativecommons.org/licenses/by/4.0"


def test_posted_content_preprint_with_supplement_and_reviews() -> None:
    record = record_of("egusphere-posted-content-supplement")

    assert record.record_id == "10.5194/egusphere-2024-1321"
    assert record.facts.type is WorkType.PREPRINT
    assert record.facts.source_type == "posted-content"
    assert record.facts.issued == PartialDate(year=2024, month=6, day=3)
    assert record.facts.title == "On the Estimation of Global Plant Water Requirement"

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

    assert record.facts.licenses is not None
    assert record.facts.licenses[0].spdx == "CC-BY-4.0"

    assert record.facts.authors is not None
    assert record.facts.authors[0].name == "Yunfei Wang"
    affiliation_rors = {
        org.ror
        for author in record.facts.authors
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
