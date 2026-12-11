"""Adapter tests for OpenAIRE research products, against captured lab payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

from bibliocanon.adapters import openaire
from bibliocanon.model import LinkKind, PartialDate, Pid, SourceRecord, WorkType
from bibliofabric.openaire import ResearchProduct
from bibliofabric.openaire.unwrapper import OpenAireUnwrapper

FETCHED_AT = datetime(2026, 12, 11, tzinfo=UTC)
FIXTURES = Path(__file__).parent / "fixtures" / "openaire"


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

    assert record.facts.title == (
        "Absolute energy level positions in tin- and lead-based halide perovskites"
    )
    assert record.facts.type is WorkType.ARTICLE
    assert record.facts.source_type == "Article"
    assert record.facts.issued == PartialDate(year=2019, month=6, day=12)
    assert record.facts.venue is not None
    assert record.facts.venue.name == "Nature Communications"
    assert record.facts.venue.issns == ["2041-1723"]
    assert record.facts.venue.issn_l is None
    assert record.facts.volume == "10"
    assert record.facts.publisher == "Springer Science and Business Media LLC"
    assert record.facts.language == "en"

    abstract = record.facts.abstract
    assert abstract is not None
    assert abstract.startswith("Metal halide perovskites are promising")
    assert "<jats:" not in abstract

    assert record.facts.authors is not None
    assert len(record.facts.authors) == 7
    tao = record.facts.authors[0]
    assert tao.name == "Shuxia Tao"
    assert tao.orcid == "0000-0002-3658-8497"
    assert tao.orcid_pending is False
    schmidt = record.facts.authors[1]
    assert schmidt.name == "Ines Schmidt"
    assert schmidt.orcid == "0000-0003-0185-6890"
    assert schmidt.orcid_pending is True
    assert sum(author.orcid_pending for author in record.facts.authors) == 3

    assert record.facts.licenses is not None
    assert {(license.raw, license.family) for license in record.facts.licenses} == {
        ("CC BY", "cc-by"),
        ("http://arxiv.org/licenses/nonexclusive-distrib/1.0/", None),
    }

    # The only project's code is "unidentified", which is not an award.
    assert record.facts.funding is not None
    assert len(record.facts.funding) == 1
    assert record.facts.funding[0].funder_name == "Deutsche Forschungsgemeinschaft"
    assert record.facts.funding[0].award is None
    assert record.facts.funding[0].funder_ids == []

    assert record.facts.metrics is not None
    assert record.facts.metrics.cited_by_count == 724
    assert record.facts.metrics.oa_status == "open"


def test_zenodo_concept_product_picks_the_first_instance_doi() -> None:
    record = record_of("zenodo-concept-versions")

    assert record.record_id == "doi_dedup___::3db75eec5db3ddafd8f1d8cf41a1669b"
    pid_of(record, "openaire", "doi_dedup___::3db75eec5db3ddafd8f1d8cf41a1669b")
    # Two top-level DOIs: the concept DOI on the first instance wins, the
    # version DOI becomes a version link, and the ``oai`` identifier is
    # not a scheme bibliocanon keeps.
    pid_of(record, "doi", "10.5281/zenodo.10465265")
    assert version_links(record) == {("doi", "10.5281/zenodo.10465264")}

    assert record.facts.title == (
        "Extending Refactoring Detection to Kotlin: A Dataset and Comparative Study"
    )
    assert record.facts.type is WorkType.DATASET
    assert record.facts.source_type == "Dataset"
    assert record.facts.issued == PartialDate(year=2024, month=1, day=6)
    assert record.facts.publisher == "Zenodo"
    assert record.facts.venue is None
    assert record.facts.language is None

    assert record.facts.authors is not None
    assert len(record.facts.authors) == 4
    hemati = record.facts.authors[0]
    assert hemati.name == "Iman Hemati Moghadam"
    assert hemati.given == "Iman"
    assert hemati.family == "Hemati Moghadam"
    assert hemati.orcid == "0000-0002-5478-9858"
    assert hemati.orcid_pending is True
    assert all(author.orcid_pending for author in record.facts.authors)
    # OpenAIRE inverted this name's own given/family fields; the adapter
    # reads the fields as the source states them.
    assert record.facts.authors[3].name == "Zaytsev Vadim"

    assert record.facts.licenses is not None
    assert len(record.facts.licenses) == 1
    assert record.facts.licenses[0].raw == "CC BY"
    assert record.facts.licenses[0].family == "cc-by"
    assert record.facts.licenses[0].spdx is None

    assert record.facts.funding is None
    assert record.facts.metrics is not None
    assert record.facts.metrics.cited_by_count == 0
    assert record.facts.metrics.oa_status == "open"
