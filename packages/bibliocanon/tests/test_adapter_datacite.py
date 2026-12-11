"""Adapter tests for DataCite DOI records, against captured lab payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

from bibliocanon.adapters import datacite
from bibliocanon.model import LinkKind, PartialDate, SourceRecord, WorkType
from bibliofabric.datacite import DataCiteDoi
from bibliofabric.unwrap import JsonApiUnwrapper

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
FIXTURES = Path(__file__).parent / "fixtures" / "datacite"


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

    assert record.facts.title == (
        "Dataset for a requirements modeling language and the Desiree framework"
    )
    assert record.facts.type is WorkType.DATASET
    assert record.facts.source_type == "Dataset"
    assert record.facts.issued == PartialDate(year=2024, month=12, day=9)
    assert record.facts.publisher == "Zenodo"

    assert record.facts.licenses is not None
    assert len(record.facts.licenses) == 1
    assert record.facts.licenses[0].spdx == "CC-BY-4.0"
    assert record.facts.licenses[0].family == "cc-by"

    assert record.facts.authors is not None
    assert len(record.facts.authors) == 8
    horkoff = record.facts.authors[1]
    assert horkoff.name == "Jennifer Horkoff"
    assert horkoff.given == "Jennifer"
    assert horkoff.family == "Horkoff"
    assert horkoff.orcid == "0000-0002-2019-5277"
    assert horkoff.affiliations[0].name == "Chalmers University of Technology"

    abstract = record.facts.abstract
    assert abstract is not None
    assert abstract.startswith("This dataset includes all the material related")
    assert record.facts.metrics is not None
    assert record.facts.metrics.cited_by_count == 4


def test_zenodo_dataset_with_funding_and_compiled_by() -> None:
    record = record_of("zenodo-funding-cc-by-nc")

    assert record.record_id == "10.5281/zenodo.10932956"
    assert links_of(record, LinkKind.VERSION) == [
        ("doi", "10.5281/zenodo.10932957", "HasVersion")
    ]
    assert links_of(record, LinkKind.RELATED) == [
        ("arxiv", "2403.15314", "IsCompiledBy"),
        ("arxiv", "2311.05400", "IsCompiledBy"),
    ]

    assert record.facts.title == (
        "AAA-100: A Curated Dataset of 3D Watertight Abdominal Aortic Aneurysm Models"
    )
    assert record.facts.issued == PartialDate(year=2024, month=4, day=5)

    assert record.facts.funding is not None
    assert len(record.facts.funding) == 1
    funding = record.facts.funding[0]
    assert funding.funder_name == "European Commission"
    assert funding.award == "101080947"
    assert [(p.scheme, p.value) for p in funding.funder_ids] == [
        ("doi", "10.13039/501100000780")
    ]

    assert record.facts.licenses is not None
    assert record.facts.licenses[0].spdx == "CC-BY-NC-4.0"
    assert record.facts.licenses[0].family == "cc-by-nc"

    assert record.facts.authors is not None
    assert record.facts.authors[0].name == "Patryk Rygiel"
    assert record.facts.authors[0].orcid == "0009-0003-8539-5581"


def test_dataverse_dataset_with_handle_and_year_only_issue_date() -> None:
    record = record_of("4tu-dataset-handle")

    assert record.record_id == "10.34894/hqqi6o"
    assert ("doi", "10.34894/hqqi6o", None) in links_of(record, LinkKind.SAME)
    assert ("handle", "10411/AIE1D3", None) in links_of(record, LinkKind.SAME)
    assert links_of(record, LinkKind.RELATED) == []

    assert record.facts.title == (
        "Who judges a book by its cover? The prevalence, structure, and "
        "correlates of physiognomic beliefs"
    )
    assert record.facts.type is WorkType.DATASET
    assert record.facts.source_type == "Dataset"
    # No day-precise ``Issued`` date exists, so the publication year wins.
    assert record.facts.issued == PartialDate(year=2019)
    assert record.facts.publisher == "DataverseNL"

    assert record.facts.licenses is not None
    assert {license.raw for license in record.facts.licenses} == {
        "info:eu-repo/semantics/openAccess",
        "cc0-1.0",
    }
    cc0 = record.facts.licenses[1]
    assert cc0.spdx == "CC0-1.0"
    assert cc0.family == "cc0"

    assert record.facts.authors is not None
    assert len(record.facts.authors) == 4
    jaeger = record.facts.authors[0]
    assert jaeger.name == "Bastian Jaeger"
    assert jaeger.orcid is None
    assert jaeger.affiliations[0].name == "Tilburg University"
    assert record.facts.metrics is not None
    assert record.facts.metrics.cited_by_count == 0
    assert record.facts.metrics.references_count == 0
