"""Adapter tests for DataCite DOI records, against captured lab payloads."""

import json
from datetime import UTC, datetime
from pathlib import Path

from bibliofabric.datacite import DataCiteDoi
from bibliofabric.datacite.models.doi import Types
from bibliofabric.unwrap import JsonApiUnwrapper

from bibliocanon.adapters.work import datacite
from bibliocanon.article_kind import ArticleKind
from bibliocanon.model import LinkKind, PartialDate
from bibliocanon.record import SourceRecord
from bibliocanon.work import Location, LocationKind, SourceMetrics, WorkFacts, WorkType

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
    # The papers that compile the dataset are work about it, not its
    # material, so they name no link.
    assert links_of(record, LinkKind.RELATED) == []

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
    assert {license.raw for license in facts.licenses} == {"cc0-1.0"}
    cc0 = facts.licenses[0]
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


def test_subjects_split_into_keywords_and_scheme_topics() -> None:
    record = record_of("4tu-dataset-handle")
    facts = facts_of(record)
    assert facts.keywords == [
        "Social Sciences",
        "Physiognomy",
        "Lay beliefs",
        "Social perception",
        "Trait inferences",
        "Social decision-making",
        "Tilburg University",
    ]
    assert facts.topics is None


def test_scheme_subject_becomes_a_topic_with_its_code() -> None:
    facts = facts_of(record_of("tuhh-ddc-relateditems"))
    assert facts.keywords is None
    assert [(topic.name, topic.scheme, topic.id) for topic in facts.topics or []] == [
        ("Natural Sciences and Mathematics::530: Physics", "ddc", "5")
    ]


def test_landing_page_and_rights_make_locations_and_open_access() -> None:
    facts = facts_of(record_of("tuhh-ddc-relateditems"))
    assert facts.licenses is not None
    license = facts.licenses[0]
    assert license.family == "cc-by"
    assert facts.locations == [
        Location(
            url="https://tore.tuhh.de/handle/11420/65811",
            pdf=False,
            kind=LocationKind.REPOSITORY,
            license=license,
        )
    ]
    assert facts.is_oa is None


def test_open_access_rights_uri_sets_is_oa() -> None:
    facts = facts_of(record_of("4tu-dataset-handle"))
    assert facts.is_oa is True
    assert facts.locations is not None
    landing = facts.locations[0]
    assert landing.kind is LocationKind.REPOSITORY
    assert landing.license is not None
    assert landing.license.family == "cc0"


def test_related_item_identifiers_follow_the_same_scheme_filter() -> None:
    record = record_of("osf-relateditem-doi")
    links = {
        (link.pid.scheme, link.pid.value, link.relation)
        for link in record.links
        if link.pid.scheme == "doi" and link.relation == "References"
    }
    assert links == {
        ("doi", "10.5281/zenodo.25088246", "References"),
        ("doi", "10.5281/zenodo.25090771", "References"),
    }


def test_references_and_cited_by_from_related_identifiers() -> None:
    facts = facts_of(record_of("zenodo-references"))
    assert facts.references is not None
    assert {ref.doi for ref in facts.references if ref.doi} == {
        "10.5281/zenodo.25058505"
    }
    arxiv = [
        ref for ref in facts.references if ref.ids and ref.ids[0].scheme == "arxiv"
    ]
    assert [ref.ids[0].value for ref in arxiv] == ["2306.11875"]
    assert facts.cited_by is None


def test_semicolon_joined_keywords_split() -> None:
    model = DataCiteDoi(
        id="10.1234/example",
        doi="10.1234/example",
        subjects=[
            {"subject": "Citation;License;; Scholarly communication"},
            {"subject": "plain keyword"},
        ],
    )
    facts = facts_of(datacite.to_record(model, fetched_at=FETCHED_AT))
    assert facts.keywords == [
        "Citation",
        "License",
        "Scholarly communication",
        "plain keyword",
    ]
    assert facts.topics is None


def test_resource_type_labels_and_general_types() -> None:
    article = facts_of(record_of("tuhh-ddc-relateditems"))
    assert article.article_kind is ArticleKind.RESEARCH
    assert article.article_kind_approximate is True
    dataset = facts_of(record_of("4tu-dataset-handle"))
    assert dataset.article_kind is None
    assert dataset.article_kind_approximate is None
    registration = facts_of(record_of("osf-relateditem-doi"))
    assert registration.article_kind is None


def test_general_type_implies_research_when_the_label_names_no_kind() -> None:
    body = json.loads((FIXTURES / "tuhh-ddc-relateditems.json").read_text())
    model = DataCiteDoi.model_validate(JsonApiUnwrapper().item(body))
    model = model.model_copy(
        update={
            "types": Types(resourceTypeGeneral="Text", resourceType="Lecture notes")
        }
    )
    facts = facts_of(datacite.to_record(model, fetched_at=FETCHED_AT))
    assert facts.article_kind is ArticleKind.RESEARCH
    assert facts.article_kind_approximate is True


def test_deposit_that_derives_from_three_papers_links_nothing() -> None:
    record = record_of("figshare-derived-from-three-papers")
    assert record.record_id == "10.6084/m9.figshare.25977025"
    assert [(link.kind, str(link.pid)) for link in record.links] == [
        (LinkKind.SAME, "doi:10.6084/m9.figshare.25977025")
    ]


def test_journal_contribution_is_a_supplement_document_not_an_article() -> None:
    record = record_of("figshare-journal-contribution")
    facts = facts_of(record)
    assert facts.type is WorkType.OTHER
    assert facts.article_kind is None
    assert facts.article_kind_approximate is None
    assert facts.source_type == "JournalArticle"
    assert links_of(record, LinkKind.SUPPLEMENT) == [
        ("doi", "10.1080/01916122.2026.2753622", "IsSupplementTo")
    ]


def test_link_kinds_cover_versions_material_and_citations_only() -> None:
    relations = {
        "IsVersionOf": LinkKind.VERSION,
        "IsDocumentedBy": LinkKind.SUPPLEMENT,
        "IsDescribedBy": LinkKind.SUPPLEMENT,
        "IsPartOf": LinkKind.PART,
        "References": LinkKind.RELATED,
        "IsDerivedFrom": None,
        "IsCompiledBy": None,
        "Reviews": None,
        "SomethingNew": None,
    }
    model = DataCiteDoi(
        id="10.1234/example",
        doi="10.1234/example",
        relatedIdentifiers=[
            {
                "relatedIdentifierType": "DOI",
                "relatedIdentifier": f"10.1234/{relation.lower()}",
                "relationType": relation,
            }
            for relation in relations
        ],
    )
    record = datacite.to_record(model, fetched_at=FETCHED_AT)
    # The record's own DOI link is the one without a relation.
    linked = {
        link.relation: link.kind for link in record.links if link.relation is not None
    }
    assert linked == {name: kind for name, kind in relations.items() if kind}
