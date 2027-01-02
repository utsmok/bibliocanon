"""Regression tests for Stream 2B fixes (BC-19 through BC-36)."""

from __future__ import annotations

from datetime import UTC, datetime

from bibliofabric.crossref.models import Work as CrossrefWork
from bibliofabric.datacite.models.doi import DataCiteDoi
from bibliofabric.europepmc.models import Article as EuropePmcArticle
from bibliofabric.oai import OaiRecord
from bibliofabric.openaire.models.research_product import ResearchProduct
from bibliofabric.openalex.models import Funder as OpenAlexFunder
from bibliofabric.orcid.models import OrcidRecord

from bibliocanon.adapters.organization import openalex as openalex_org
from bibliocanon.adapters.person import orcid as orcid_adapter
from bibliocanon.adapters.work import crossref, datacite, europepmc, oai, openaire
from bibliocanon.fusion import fuse
from bibliocanon.model import (
    ConflictLevel,
    Funding,
    License,
    Link,
    LinkKind,
    OrgRef,
    PartialDate,
    PersonRef,
    Pid,
    VenueRef,
)
from bibliocanon.organization import Organization, OrganizationFacts, split_acronyms
from bibliocanon.person import PersonFacts
from bibliocanon.project import Project, ProjectFacts
from bibliocanon.record import SourceRecord
from bibliocanon.rules import compare_text, compare_urls, url_key
from bibliocanon.vocab import language_of, location_license
from bibliocanon.work import Work, WorkFacts, WorkType, compare_venues

FETCHED_AT = datetime(2026, 12, 19, tzinfo=UTC)


def test_bc19_compare_text_is_pairwise() -> None:
    # "a" is a prefix of both "a b" and "a c", so comparing only against
    # values[0] missed the conflict between "a b" and "a c".
    assert compare_text(["a", "a b", "a c"]) is ConflictLevel.CONFLICT
    assert compare_text(["a", "a b", "a b c"]) is ConflictLevel.NONE


def test_bc20_compare_venues_includes_issn_l_and_checks_pairwise() -> None:
    assert (
        compare_venues(
            [
                VenueRef(issn_l="2041-1723"),
                VenueRef(issns=["0000-0000"]),
            ]
        )
        is ConflictLevel.CONFLICT
    )
    assert (
        compare_venues(
            [
                VenueRef(issn_l="2041-1723"),
                VenueRef(issns=["2041-1723", "1234-5678"]),
            ]
        )
        is ConflictLevel.NONE
    )
    # First venue overlaps both, but second and third are disjoint.
    assert (
        compare_venues(
            [
                VenueRef(issns=["1111-1111", "2222-2222"]),
                VenueRef(issns=["1111-1111"]),
                VenueRef(issns=["2222-2222"]),
            ]
        )
        is ConflictLevel.CONFLICT
    )


def test_bc23_fuse_funding_uses_funder_aware_award_code() -> None:
    doi_link = [Link(kind=LinkKind.SAME, pid=Pid(scheme="doi", value="10.1000/test"))]
    records = [
        SourceRecord(
            source="crossref",
            record_id="10.1000/test",
            fetched_at=FETCHED_AT,
            links=doi_link,
            facts=WorkFacts(
                funding=[
                    Funding(
                        funder_name="National Institutes of Health",
                        funder_ids=[Pid(scheme="doi", value="10.13039/100000002")],
                        award="5R01CA258298-05",
                    )
                ]
            ),
        ),
        SourceRecord(
            source="openalex",
            record_id="W123",
            fetched_at=FETCHED_AT,
            links=doi_link,
            facts=WorkFacts(
                funding=[
                    Funding(
                        funder_name="NIH",
                        funder_ids=[Pid(scheme="ror", value="01cwqze88")],
                        award="R01CA258298",
                    )
                ]
            ),
        ),
        SourceRecord(
            source="europepmc",
            record_id="MED:123",
            fetched_at=FETCHED_AT,
            links=doi_link,
            facts=WorkFacts(
                funding=[
                    Funding(
                        funder_name="National Institutes of Health",
                        award="1R01CA258298-01A1",
                    )
                ]
            ),
        ),
    ]
    entities = fuse(records)
    assert len(entities) == 1
    work = entities[0]
    assert isinstance(work, Work)
    assert work.funding is not None
    assert len(work.funding) == 1
    assert sorted(work.funding[0].sources) == ["crossref", "europepmc", "openalex"]


def test_bc25_url_key_normalizes_doi_resolvers() -> None:
    canonical = "doi.org/10.1000/xyz"
    assert url_key("https://doi.org/10.1000/xyz") == canonical
    assert url_key("http://dx.doi.org/10.1000/xyz/") == canonical
    assert url_key("https://www.hx.doi.org/10.1000/xyz") == canonical
    assert url_key("https://dx.doi.org/") == "doi.org"
    assert url_key("https://dx.doi.org.example/path") == "dx.doi.org.example/path"


def test_urls_on_one_site_differ_only_in_a_minor_way() -> None:
    """Journal homepages on two hosts of one site are the same site; two
    sites, or two tenants of shared hosting, still conflict."""
    minor = ConflictLevel.MINOR
    assert (
        compare_urls(["https://link.springer.com/journal/1", "http://springer.com/x"])
        is minor
    )
    assert (
        compare_urls(["https://www.tandf.co.uk/a", "https://journals.tandf.co.uk/b"])
        is minor
    )
    conflict = ConflictLevel.CONFLICT
    assert compare_urls(["https://tandf.co.uk/", "https://wiley.co.uk/"]) is conflict
    assert (
        compare_urls(["https://a.wordpress.com/", "https://b.wordpress.com/"])
        is conflict
    )
    assert (
        compare_urls(["http://elsevier.com/j", "https://sciencedirect.com/j"])
        is conflict
    )


def test_bc26_project_fusers_merge_name_only_into_pid_entries() -> None:
    award_link = [Link(kind=LinkKind.SAME, pid=Pid(scheme="award", value="EC/999"))]
    records = [
        SourceRecord(
            source="nihreporter",
            record_id="1",
            fetched_at=FETCHED_AT,
            links=award_link,
            facts=ProjectFacts(
                investigators=[PersonRef(name="Jane Doe")],
                participants=[OrgRef(name="University of Twente")],
            ),
        ),
        SourceRecord(
            source="openaire",
            record_id="2",
            fetched_at=FETCHED_AT,
            links=award_link,
            facts=ProjectFacts(
                investigators=[
                    PersonRef(
                        name="Jane Doe",
                        orcid="0000-0002-1825-0097",
                        affiliations=[
                            OrgRef(name="University of Twente", ror="006hf6230")
                        ],
                    ),
                    PersonRef(
                        name="Jane Doe",
                        orcid="0000-0001-2345-6789",
                    ),
                ],
                participants=[
                    OrgRef(
                        name="University of Twente",
                        ror="006hf6230",
                        country="NL",
                    ),
                    OrgRef(
                        name="University of Twente",
                        ror="04jsz6e67",
                    ),
                ],
            ),
        ),
    ]
    entities = fuse(records)
    assert len(entities) == 1
    project = entities[0]
    assert isinstance(project, Project)
    assert project.investigators is not None
    assert [(p.name, p.orcid) for p in project.investigators] == [
        ("Jane Doe", "0000-0002-1825-0097"),
        ("Jane Doe", "0000-0001-2345-6789"),
    ]
    assert project.participants is not None
    assert [(o.name, o.ror, o.country) for o in project.participants] == [
        ("University of Twente", "006hf6230", "NL"),
        ("University of Twente", "04jsz6e67", None),
    ]


def test_bc27_language_of_handles_bcp47_and_iso_639_2() -> None:
    assert language_of("en-US") == "en"
    assert language_of("pt-BR") == "pt"
    assert language_of("eng-GB") == "en"
    assert language_of("und-Latn") is None
    assert language_of("dut/nld") == "nl"
    assert language_of("cze") == "cs"
    assert language_of("ces") == "cs"
    assert language_of("slo") == "sk"
    assert language_of("rum") == "ro"
    assert language_of("pol") == "pl"
    assert language_of("gre") == "el"
    assert language_of("per") == "fa"
    assert language_of("tur") == "tr"
    assert language_of("kor") == "ko"
    assert language_of("wel") == "cy"
    assert language_of("baq") == "eu"


def test_bc28_location_license_prefers_spdx() -> None:
    unversioned = License(raw="CC BY", spdx=None, family="cc-by")
    versioned = License(
        raw="https://creativecommons.org/licenses/by/4.0/",
        spdx="CC-BY-4.0",
        family="cc-by",
    )
    assert location_license([unversioned, versioned]) == versioned
    assert location_license([unversioned]) == unversioned


def test_bc29_empty_venue_returns_none_even_with_pages_vol_issue() -> None:
    dc_model = DataCiteDoi(
        id="10.1234/dc-venue",
        doi="10.1234/dc-venue",
        container={"volume": "12", "issue": "3", "firstPage": "1", "lastPage": "10"},
    )
    dc_facts = datacite.to_record(dc_model, fetched_at=FETCHED_AT).facts
    assert isinstance(dc_facts, WorkFacts)
    assert dc_facts.venue is None

    oa_model = ResearchProduct.model_validate(
        {
            "id": "openaire____::venue",
            "container": {"vol": "12", "iss": "3", "sp": "1", "ep": "10"},
        }
    )
    oa_facts = openaire.to_record(oa_model, fetched_at=FETCHED_AT).facts
    assert isinstance(oa_facts, WorkFacts)
    assert oa_facts.venue is None

    oa_with_issn_l = ResearchProduct.model_validate(
        {
            "id": "openaire____::venue2",
            "container": {"issnLinking": "2041-1723"},
        }
    )
    facts = openaire.to_record(oa_with_issn_l, fetched_at=FETCHED_AT).facts
    assert isinstance(facts, WorkFacts)
    assert facts.venue == VenueRef(issn_l="2041-1723")


def test_bc30_datacite_org_creator_and_rights_order() -> None:
    model = DataCiteDoi(
        id="10.1234/dc-bc30",
        doi="10.1234/dc-bc30",
        creators=[
            {
                "name": "World Health Organization",
                "nameType": "Organizational",
            }
        ],
        rightsList=[
            {
                "rightsUri": "info:eu-repo/semantics/openAccess",
                "rights": "Open Access",
            },
            {
                "rightsUri": "https://creativecommons.org/licenses/by/4.0/",
                "rights": "Creative Commons Attribution 4.0",
            },
            {
                "rightsIdentifier": "cc0-1.0",
                "rightsUri": "https://creativecommons.org/licenses/by/4.0/",
                "rights": "Some text",
            },
        ],
    )
    facts = datacite.to_record(model, fetched_at=FETCHED_AT).facts
    assert isinstance(facts, WorkFacts)
    assert facts.authors is not None
    author = facts.authors[0]
    assert author.name == "World Health Organization"
    assert author.given is None
    assert author.family is None
    assert facts.licenses is not None
    assert [(lic.raw, lic.spdx) for lic in facts.licenses] == [
        ("https://creativecommons.org/licenses/by/4.0/", "CC-BY-4.0"),
        ("cc0-1.0", "CC0-1.0"),
    ]


def test_bc31_crossref_primary_dedup_and_host_org() -> None:
    model = CrossrefWork.model_validate(
        {
            "DOI": "10.1000/bc31",
            "URL": "https://example.org/article",
            "resource": {"primary": {"URL": "https://example.org/article/"}},
            "container-title": ["Journal of Testing"],
            "publisher": "Test Press",
            "link": [
                {
                    "URL": "https://example.org/article.pdf",
                    "content-type": "application/pdf",
                    "intended-application": "unspecified",
                }
            ],
        }
    )
    facts = crossref.to_record(model, fetched_at=FETCHED_AT).facts
    assert isinstance(facts, WorkFacts)
    assert facts.locations is not None
    assert len(facts.locations) == 2
    landing, pdf = facts.locations
    assert landing.primary is True
    assert landing.host == "Journal of Testing"
    assert landing.host_org == OrgRef(name="Test Press")
    assert pdf.primary is None
    assert pdf.pdf is True
    assert pdf.host == "Journal of Testing"
    assert pdf.host_org == OrgRef(name="Test Press")


def test_bc32_oai_blank_subjects_conferenceobject_and_location_is_oa() -> None:
    record = OaiRecord.model_validate(
        {
            "header": {
                "identifier": "oai:example:bc32",
                "datestamp": "2026-12-19",
            },
            "metadata_prefix": "oai_dc",
            "dublin_core": {
                "type": ["info:eu-repo/semantics/conferenceObject"],
                "subject": ["", "   ", "; ; ", "topic a; ; topic b"],
                "rights": ["info:eu-repo/semantics/openAccess"],
                "identifier": ["https://example.org/paper.pdf"],
            },
        }
    )
    facts = oai.oai_work(record, fetched_at=FETCHED_AT).facts
    assert isinstance(facts, WorkFacts)
    assert facts.type is WorkType.PROCEEDINGS_ARTICLE
    assert facts.keywords == ["topic a", "topic b"]
    assert facts.is_oa is True
    assert facts.locations is not None
    assert facts.locations[0].is_oa is True


def test_bc33_guarded_int_parses_and_orcid_doi_preserved() -> None:
    # A non-ASCII year drops the date; an unreadable month keeps the year.
    employments = [
        {"year": {"value": "٢٠٢٤"}},
        {"year": {"value": "2024"}, "month": {"value": "xx"}},
    ]
    orcid_model = OrcidRecord.model_validate(
        {
            "orcid-identifier": {"path": "0000-0002-1825-0097"},
            "activities-summary": {
                "employments": {
                    "affiliation-group": [
                        {
                            "summaries": [
                                {
                                    "employment-summary": {
                                        "organization": {"name": "Org"},
                                        "start-date": start,
                                    }
                                }
                                for start in employments
                            ]
                        }
                    ]
                },
                "works": {
                    "group": [
                        {
                            "work-summary": [
                                {
                                    "title": {"title": {"value": "Paper"}},
                                    "publication-date": {"year": {"value": "202x"}},
                                    "external-ids": {
                                        "external-id": [
                                            {
                                                "external-id-type": "doi",
                                                "external-id-value": "10.1000/good",
                                            },
                                            {
                                                "external-id-type": "doi",
                                                "external-id-value": "not-a-doi",
                                            },
                                        ]
                                    },
                                }
                            ]
                        }
                    ]
                },
            },
        }
    )
    p_facts = orcid_adapter.to_record(orcid_model, fetched_at=FETCHED_AT).facts
    assert isinstance(p_facts, PersonFacts)
    assert p_facts.works is not None
    assert p_facts.works[0].doi == "10.1000/good"
    assert p_facts.works[0].year is None
    assert p_facts.affiliations is not None
    assert [a.start for a in p_facts.affiliations] == [None, PartialDate(year=2024)]

    issued = []
    for pub_year in ("٢٠٢٤", "24", "2024"):
        article = EuropePmcArticle.model_validate(
            {"source": "MED", "id": "1", "pubYear": pub_year}
        )
        facts = europepmc.to_record(article, fetched_at=FETCHED_AT).facts
        assert isinstance(facts, WorkFacts)
        issued.append(facts.issued)
    assert issued == [None, None, PartialDate(year=2024)]


def test_bc34_openalex_funder_prefixes_numeric_crossref_id() -> None:
    model = OpenAlexFunder.model_validate(
        {
            "id": "https://openalex.org/F999",
            "display_name": "Example Funder",
            "ids": {"crossref": " 501100003246 "},
        }
    )
    record = openalex_org.funder_to_record(model, fetched_at=FETCHED_AT)
    assert Pid(scheme="doi", value="10.13039/501100003246") in record.same_pids()


def test_bc35_split_acronyms_requires_short_and_mostly_uppercase() -> None:
    acronyms, extra_names = split_acronyms(
        ["NWO", "ZWO", "ITC", "U PENN", "TUe", "Bundesministerium", "University"],
        names=[],
    )
    assert acronyms == ["NWO", "ZWO", "ITC", "U PENN", "TUe"]
    assert extra_names == ["Bundesministerium", "University"]


def test_bc36_organization_domains_use_domain_key() -> None:
    ror_link = [Link(kind=LinkKind.SAME, pid=Pid(scheme="ror", value="006hf6230"))]
    records = [
        SourceRecord(
            source="ror",
            record_id="006hf6230",
            fetched_at=FETCHED_AT,
            links=ror_link,
            facts=OrganizationFacts(domains=["utwente.nl", "a-b.nl"]),
        ),
        SourceRecord(
            source="wikidata",
            record_id="Q1547084",
            fetched_at=FETCHED_AT,
            links=ror_link,
            facts=OrganizationFacts(domains=[" UTwente.NL. ", "a b.nl"]),
        ),
    ]
    entities = fuse(records)
    assert len(entities) == 1
    org = entities[0]
    assert isinstance(org, Organization)
    assert org.domains == ["utwente.nl", "a-b.nl", "a b.nl"]
