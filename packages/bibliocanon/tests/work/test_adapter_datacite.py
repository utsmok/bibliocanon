"""Adapter tests for DataCite DOI records, against captured lab payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

from bibliocanon.adapters.work import datacite
from bibliocanon.model import LinkKind, PartialDate
from bibliocanon.record import SourceRecord
from bibliocanon.work import SourceMetrics, WorkFacts, WorkType
from bibliofabric.datacite import DataCiteDoi
from bibliofabric.unwrap import JsonApiUnwrapper

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
FIXTURES = Path(__file__).parent.parent / "fixtures" / "work" / "datacite"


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
    """Unwrap one captured DataCite response body the way the client does."""
    body = json.loads((FIXTURES / f"{name}.json").read_text())
    resource = JsonApiUnwrapper().item(body)
    return datacite.to_record(
        DataCiteDoi.model_validate(resource), fetched_at=FETCHED_AT
    )


def links_of(record: SourceRecord, kind: LinkKind) -> list[tuple[str, str, str | None]]:
    return [
        (link.pid.scheme, link.pid.value, link.relation)
        for link in record.links
        if link.kind is kind
    ]


def test_zenodo_dataset_with_supplements_and_versions() -> None:
    record = record_of("zenodo-has-version-supplements")
    facts = facts_of(record)
    metrics = metrics_of(record)

    assert record.source == "datacite"
    assert record.record_id == "10.5281/zenodo.14330484"
    assert ("doi", "10.5281/zenodo.14330484", None) in links_of(record, LinkKind.SAME)

    supplements = links_of(record, LinkKind.SUPPLEMENT)
    assert supplements == [
        ("doi", "10.3233/978-1-61499-438-1-344", "IsSupplementTo"),
        ("doi", "10.1109/re.2014.6912271", "IsSupplementTo"),
        ("doi", "10.1007/978-3-319-16101-3_11", "IsSupplementTo"),
        ("doi", "10.1007/978-3-319-39696-5_14", "IsSupplementTo"),
        ("arxiv", "1604.03184", "IsSupplementTo"),
    ]
    assert links_of(record, LinkKind.VERSION) == [
        ("doi", "10.5281/zenodo.14330485", "HasVersion")
    ]

    assert facts.title == (
        "Dataset for a requirements modeling language and the Desiree framework"
    )
    assert facts.type is WorkType.DATASET
    assert facts.source_type == "Dataset"
    assert facts.issued == PartialDate(year=2024, month=12, day=9)
    assert facts.publisher == "Zenodo"

    assert facts.licenses is not None
    assert len(facts.licenses) == 1
    assert facts.licenses[0].spdx == "CC-BY-4.0"
    assert facts.licenses[0].family == "cc-by"

    assert facts.authors is not None
    assert len(facts.authors) == 8
    horkoff = facts.authors[1]
    assert horkoff.name == "Jennifer Horkoff"
    assert horkoff.given == "Jennifer"
    assert horkoff.family == "Horkoff"
    assert horkoff.orcid == "0000-0002-2019-5277"
    assert horkoff.affiliations[0].name == "Chalmers University of Technology"

    abstract = facts.abstract
    assert abstract is not None
    assert abstract.startswith("This dataset includes all the material related")
    assert metrics.cited_by_count == 4


def test_zenodo_dataset_with_funding_and_compiled_by() -> None:
    record = record_of("zenodo-funding-cc-by-nc")
    facts = facts_of(record)

    assert record.record_id == "10.5281/zenodo.10932956"
    assert links_of(record, LinkKind.VERSION) == [
        ("doi", "10.5281/zenodo.10932957", "HasVersion")
    ]
    assert links_of(record, LinkKind.RELATED) == [
        ("arxiv", "2403.15314", "IsCompiledBy"),
        ("arxiv", "2311.05400", "IsCompiledBy"),
    ]

    assert facts.title == (
        "AAA-100: A Curated Dataset of 3D Watertight Abdominal Aortic Aneurysm Models"
    )
    assert facts.issued == PartialDate(year=2024, month=4, day=5)

    assert facts.funding is not None
    assert len(facts.funding) == 1
    funding = facts.funding[0]
    assert funding.funder_name == "European Commission"
    assert funding.award == "101080947"
    assert [(p.scheme, p.value) for p in funding.funder_ids] == [
        ("doi", "10.13039/501100000780")
    ]

    assert facts.licenses is not None
    assert facts.licenses[0].spdx == "CC-BY-NC-4.0"
    assert facts.licenses[0].family == "cc-by-nc"

    assert facts.authors is not None
    assert facts.authors[0].name == "Patryk Rygiel"
    assert facts.authors[0].orcid == "0009-0003-8539-5581"


def test_dataverse_dataset_with_handle_and_year_only_issue_date() -> None:
    record = record_of("4tu-dataset-handle")
    facts = facts_of(record)
    metrics = metrics_of(record)

    assert record.record_id == "10.34894/hqqi6o"
    assert ("doi", "10.34894/hqqi6o", None) in links_of(record, LinkKind.SAME)
    assert ("handle", "10411/AIE1D3", None) in links_of(record, LinkKind.SAME)
    assert links_of(record, LinkKind.RELATED) == []

    assert facts.title == (
        "Who judges a book by its cover? The prevalence, structure, and "
        "correlates of physiognomic beliefs"
    )
    assert facts.type is WorkType.DATASET
    assert facts.source_type == "Dataset"
    # No day-precise ``Issued`` date exists, so the publication year wins.
    assert facts.issued == PartialDate(year=2019)
    assert facts.publisher == "DataverseNL"

    assert facts.licenses is not None
    assert {license.raw for license in facts.licenses} == {
        "info:eu-repo/semantics/openAccess",
        "cc0-1.0",
    }
    cc0 = facts.licenses[1]
    assert cc0.spdx == "CC0-1.0"
    assert cc0.family == "cc0"

    assert facts.authors is not None
    assert len(facts.authors) == 4
    jaeger = facts.authors[0]
    assert jaeger.name == "Bastian Jaeger"
    assert jaeger.orcid is None
    assert jaeger.affiliations[0].name == "Tilburg University"
    assert metrics.cited_by_count == 0
    assert metrics.references_count == 0
